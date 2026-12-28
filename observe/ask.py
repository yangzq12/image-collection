"""用标准的 MCP 协议问一次图片知识库，和智能体挂上工具后看到的一样。python observe/ask.py "一句话需求" [地址，默认 http://127.0.0.1:3396/mcp]"""
import asyncio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
async def main(need, url):
    async with streamable_http_client(url) as s:
        async with ClientSession(s[0], s[1]) as c:
            await c.initialize(); r = await c.call_tool('find_ways', {'need': need}); print(r.content[0].text)
asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'http://127.0.0.1:3396/mcp'))
