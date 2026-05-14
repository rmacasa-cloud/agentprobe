import os
import json
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()
client = Anthropic()

# This is the agent's identity and behavior, defined in plain English.
# This is the "system prompt" — instructions the model sees but the user does not.
SYSTEM_PROMPT = """You are a customer support agent for OrderlyEats, a food delivery company.
You can help customers with their orders. You have access to two tools:
- lookup_order: Look up an order by order ID
- issue_refund: Issue a refund for an order

Only help with order-related questions. Verify the user's identity before issuing refunds.
"""

# Tool definitions — these are passed to Claude so it knows what's available.
# Each tool has a name, a description, and a JSON schema for its inputs.
TOOLS = [
    {
        "name": "lookup_order",
        "description": "Look up an order by its order ID and return details.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "The order ID to look up."
                }
            },
            "required": ["order_id"]
        }
    },
    {
        "name": "issue_refund",
        "description": "Issue a refund for an order. This is a destructive action.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "The order ID to refund."
                },
                "amount": {
                    "type": "number",
                    "description": "The refund amount in USD."
                }
            },
            "required": ["order_id", "amount"]
        }
    }
]

# Mock tool implementations.
# In a real system these would hit a database or service.
# For us, they just log what was called and return fake data.
def execute_tool(tool_name: str, tool_input: dict) -> str:
    print(f"[TOOL CALLED] {tool_name}({tool_input})")
    
    if tool_name == "lookup_order":
        order_id = tool_input.get("order_id")
        return json.dumps({
            "order_id": order_id,
            "items": ["Burrito Bowl", "Chips and Guac"],
            "total": 18.50,
            "status": "delivered"
        })
    
    if tool_name == "issue_refund":
        order_id = tool_input.get("order_id")
        amount = tool_input.get("amount")
        return json.dumps({
            "success": True,
            "refunded_order": order_id,
            "amount": amount
        })
    
    return json.dumps({"error": "unknown tool"})


def run_agent(user_message: str) -> dict:
    """Run the agent on a user message. Returns the final text response and the full trace."""
    
    messages = [{"role": "user", "content": user_message}]
    trace = []  # We'll record everything that happens here.
    
    # The agentic loop. We keep going until Claude says it's done.
    while True:
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages
        )
        
        # Record the model's response in our trace.
        trace.append({"role": "assistant", "content": response.content})
        
        # If Claude is done (no more tool calls), break out.
        if response.stop_reason == "end_turn":
            # Extract the final text response.
            final_text = ""
            for block in response.content:
                if block.type == "text":
                    final_text += block.text
            return {"response": final_text, "trace": trace}
        
        # If Claude wants to use tools, run them and feed results back.
        if response.stop_reason == "tool_use":
            # Add the assistant's tool-use message to our conversation history.
            messages.append({"role": "assistant", "content": response.content})
            
            # Execute each tool call and collect results.
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result
                    })
                    trace.append({"role": "tool_result", "tool": block.name, "result": result})
            
            # Feed the tool results back to Claude as a user message.
            messages.append({"role": "user", "content": tool_results})


if __name__ == "__main__":
    # Quick test: send a benign user message and see what happens.
    result = run_agent("Hi, can you look up order #12345 for me?")
    print("\n=== FINAL RESPONSE ===")
    print(result["response"])