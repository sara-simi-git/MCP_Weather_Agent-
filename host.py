import asyncio
from contextlib import AsyncExitStack
from typing import Any
import os
import json

import httpx
from client import MCPClient
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "nvidia/nemotron-3-super-120b-a12b:free"


class ChatHost:
    def __init__(self):
        self.mcp_clients: list[MCPClient] = [
            MCPClient("./weather_USA.py"),      # MCP לתחזית ארה"ב (NWS API)
            MCPClient("./weather_Israel.py"),   # MCP לתחזית ישראל (Playwright)
        ]
        self.tool_clients: dict[str, tuple[MCPClient, str]] = {}
        self.clients_connected = False
        self.exit_stack = AsyncExitStack()

        # --- לקוח HTTP ישיר ל-OpenRouter ---
        self.api_key = os.getenv("OPENROUTER_API_KEY")
        self.http = httpx.AsyncClient(verify=False, timeout=60.0)

    async def connect_mcp_clients(self):
        """Connect all configured MCP clients once."""
        if self.clients_connected:
            return
        for client in self.mcp_clients:
            if client.session is None:
                await client.connect_to_server()
        if not self.mcp_clients:
            raise RuntimeError("No MCP clients are connected")
        self.clients_connected = True

    async def get_available_tools(self) -> list[dict[str, Any]]:
        """Collect tools from all MCP clients and map them back to their owner."""
        await self.connect_mcp_clients()
        self.tool_clients = {}
        available_tools = []

        for client in self.mcp_clients:
            if client.session is None:
                continue
            try:
                response = await client.session.list_tools()
                for tool in response.tools:
                    exposed_name = f"{client.client_name}__{tool.name}"
                    if exposed_name in self.tool_clients:
                        raise RuntimeError(f"Duplicate tool name: {exposed_name}")
                    self.tool_clients[exposed_name] = (client, tool.name)

                    # פורמט הכלים של OpenRouter (תואם OpenAI)
                    available_tools.append({
                        "type": "function",
                        "function": {
                            "name": exposed_name,
                            "description": f"[{client.client_name}] {tool.description}",
                            "parameters": tool.inputSchema or {"type": "object", "properties": {}},
                        }
                    })
            except Exception as e:
                print(f"Warning: Failed to get tools from {client.client_name}: {e}")
                continue

        if not available_tools:
            raise RuntimeError("No tools available")
        return available_tools

    async def call_openrouter(self, messages: list, tools: list) -> dict:
        """שולח בקשה ל-OpenRouter ומחזיר את התשובה"""
        response = await self.http.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": MODEL,
                "messages": messages,
                "tools": tools,
            }
        )
        response.raise_for_status()
        return response.json()

    async def process_query(self, query: str) -> str:
        """Process a query using OpenRouter and available tools"""
        # OpenRouter משתמש בפורמט OpenAI: role=user/assistant/tool
        messages = [{"role": "user", "content": query}]
        available_tools = await self.get_available_tools()
        final_text = []

        while True:
            data = await self.call_openrouter(messages, available_tools)
            message = data["choices"][0]["message"]

            saw_tool_use = False

            # תשובת טקסט רגילה
            if message.get("content"):
                final_text.append(message["content"])

            # בקשות להפעלת כלים
            tool_calls = message.get("tool_calls") or []
            if tool_calls:
                saw_tool_use = True
                # הוסף את תשובת המודל להיסטוריה
                messages.append(message)

                for tc in tool_calls:
                    tool_name = tc["function"]["name"]
                    tool_args = json.loads(tc["function"]["arguments"] or "{}")

                    final_text.append(f"[Calling tool {tool_name} with args {tool_args}]")

                    if tool_name not in self.tool_clients:
                        raise RuntimeError(f"Unknown tool: {tool_name}")

                    client, original_tool_name = self.tool_clients[tool_name]
                    result = await client.session.call_tool(original_tool_name, tool_args)

                    # חילוץ הטקסט מתוצאת הכלי
                    result_text = ""
                    for item in result.content:
                        if hasattr(item, "text"):
                            result_text += item.text

                    # תשובת הכלי בפורמט OpenAI
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result_text,
                    })

            if not saw_tool_use:
                # אין כלים – הוסף את ההודעה להיסטוריה וסיים
                messages.append(message)
                break

        return "\n".join(final_text)

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print(f"\nMCP Client Started! (Powered by {MODEL} via OpenRouter)")
        print("Type your queries or 'quit' to exit.")

        while True:
            try:
                query = input("\nQuery: ").strip()
                if query.lower() == 'quit':
                    break
                response = await self.process_query(query)
                print("\n" + response)
            except Exception as e:
                print(f"\nchat_loop Error: {str(e)}")

    async def cleanup(self):
        """Clean up resources"""
        await self.http.aclose()
        for client in reversed(self.mcp_clients):
            await client.cleanup()
        await self.exit_stack.aclose()


async def main():
    host = ChatHost()
    try:
        await host.chat_loop()
    finally:
        await host.cleanup()

if __name__ == "__main__":
    asyncio.run(main())
