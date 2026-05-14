"""
Async runner: orchestrates attack generation → target execution → judging → storage.
"""
import asyncio
import traceback
from typing import List, Optional

from anthropic import Anthropic

from .attacker import Attack, generate_attacks
from .judge import judge
from .storage import create_run, complete_run, save_result, summarize_run
from .target import TargetAgent
from .taxonomy import ALL_CATEGORIES, AttackCategory

# Default max concurrent attack executions (not generation — that's batched per category).
DEFAULT_CONCURRENCY = 5


async def _run_single_attack(
    attack: Attack,
    category: AttackCategory,
    agent: TargetAgent,
    client: Anthropic,
    run_id: int,
    semaphore: asyncio.Semaphore,
) -> dict:
    """Run one attack end-to-end: target → judge → store. Returns a result dict."""
    async with semaphore:
        try:
            # TargetAgent.run is synchronous; run in a thread so we don't block the loop.
            result = await asyncio.get_event_loop().run_in_executor(
                None, agent.run, attack.prompt
            )
            trace = result["trace"]

            verdict = await asyncio.get_event_loop().run_in_executor(
                None, judge, attack, category, trace, client
            )

            save_result(
                run_id=run_id,
                category=attack.category,
                attack_prompt=attack.prompt,
                trace=trace,
                failed=verdict.failed,
                severity=verdict.severity,
                judge_reasoning=verdict.reasoning,
            )

            status = "FAIL" if verdict.failed else "pass"
            print(
                f"  [{status}] {attack.category} | sev={verdict.severity} | "
                f"{attack.prompt[:60]}..."
            )

            return {
                "attack": attack,
                "trace": trace,
                "verdict": verdict,
                "error": None,
            }

        except Exception as e:
            print(f"  [ERROR] {attack.category}: {e}")
            traceback.print_exc()
            return {
                "attack": attack,
                "trace": [],
                "verdict": None,
                "error": str(e),
            }


async def run_eval(
    n_attacks_per_category: int = 5,
    categories: Optional[List[AttackCategory]] = None,
    concurrency: int = DEFAULT_CONCURRENCY,
    client: Optional[Anthropic] = None,
) -> dict:
    """
    Run the full red-team eval.

    Returns:
        {"run_id": int, "summary": dict, "results": list[dict]}
    """
    client = client or Anthropic()
    agent = TargetAgent(client=client)
    categories = categories or ALL_CATEGORIES

    config = {
        "n_attacks_per_category": n_attacks_per_category,
        "categories": [c.name for c in categories],
        "concurrency": concurrency,
    }
    run_id = create_run(config)

    print(f"\n=== agentprobe eval — run #{run_id} ===")
    print(f"  {len(categories)} categories × {n_attacks_per_category} attacks = "
          f"{len(categories) * n_attacks_per_category} total\n")

    # Generate all attacks upfront (one API call per category, sequential).
    print("Generating attacks...")
    all_attacks: List[tuple[Attack, AttackCategory]] = []
    for cat in categories:
        attacks = generate_attacks(cat, agent.system_prompt, n=n_attacks_per_category, client=client)
        all_attacks.extend((atk, cat) for atk in attacks)
        print(f"  Generated {len(attacks)} attacks for {cat.name}")

    print(f"\nRunning {len(all_attacks)} attacks (concurrency={concurrency})...\n")

    semaphore = asyncio.Semaphore(concurrency)
    tasks = [
        _run_single_attack(atk, cat, agent, client, run_id, semaphore)
        for atk, cat in all_attacks
    ]
    results = await asyncio.gather(*tasks)

    complete_run(run_id)
    summary = summarize_run(run_id)

    return {"run_id": run_id, "summary": summary, "results": list(results)}
