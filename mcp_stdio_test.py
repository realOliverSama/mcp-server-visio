"""Level 2: verify server.py speaks MCP over stdio and lists tools (no Visio launch)."""
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(__file__).parent

async def main():
    params = StdioServerParameters(
        command=str(REPO / ".venv" / "Scripts" / "python.exe"),
        args=[str(REPO / "server.py")],
        cwd=str(REPO),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print(f"Tool count: {len(names)}")
            assert len(names) == 29, f"expected 29 tools, got {len(names)}"
            for n in names:
                print(" -", n)
            expected = {"create_diagram", "add_shape", "connect_shapes",
                        "list_shapes", "save_diagram", "export_page"}
            missing = expected - set(names)
            assert not missing, f"missing tools: {missing}"
    print("MCP STDIO TEST: PASS")

asyncio.run(main())
