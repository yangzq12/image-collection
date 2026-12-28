"""图片知识库的 MCP 工具：一句话进去，别人表达类似意思时用过的办法出来。
python observe/serve.py　　　　标准输入输出，给本机的智能体挂载
python observe/serve.py 3396　　HTTP（只听本机）：/mcp 给智能体，/find 给查看网页"""
import json, sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).parent))
from mcp.server import MCPServer
from starlette.responses import JSONResponse
from lookup import Library, OUT, NOW, plain
LIB = Library(*(json.loads((OUT / f).read_text()) for f in NOW))
app = MCPServer('图片知识库', instructions='想做一张图、还没想好怎么表达时，先用它查几个办法。')

@app.tool(structured_output=False)
def find_ways(need: str) -> str:
    """查一张图可以怎么表达。need 用一句话写清想让谁明白什么，有顾虑、有事实也写上，比如「行李箱的主图，就说它轻，老人一只手也能举上火车的行李架」。
    返回两样：
    - 难处是使用排在首位的办法前要核对的问题。
    - 办法：可以用的 12 种办法。按题目与适用条件和案例的字词相关度排序。名字（name）、什么时候用（when）、怎么做（how）、三个真实例子（examples，想说的意思 → 画面怎么表达）。
    怎么用：先自己想两三个画面，再挑两三种办法各套一个，留住想法，换成自己的主体、场景和文案，不照抄；最后放在一起挑，先看哪个正好解开了难处，再看是不是一眼就懂、过后记得住。绕了弯却要多想一步才明白的，不如直说。
    想法定下来再写提示词，不要一边想点子一边惦记排版，那样只会挑最好画的。拿不准时，不用库、直接写的也画一张，放在一起挑。
    对照表、步骤、通知这类只要查得到、看得清的图，两样都是空的：直接把信息摆清楚就好，不用绕弯。"""
    need = need.strip()[:500]
    return json.dumps(plain(LIB.answer(need)), ensure_ascii=False, indent=1) if need else '还没有需求。用一句话写清想让谁明白什么，再查一次。'

@app.custom_route('/find', methods=['POST'])
async def find(request):
    need = str((await request.json()).get('need', ''))[:500].strip()
    return JSONResponse(LIB.answer(need) if need else {'难处': '', '办法': []})

if __name__ == '__main__':
    app.run('streamable-http', host='127.0.0.1', port=int(sys.argv[1])) if len(sys.argv) > 1 else app.run()
