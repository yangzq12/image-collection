# 图片知识库

给出一句做图需求，获得一到三套能交给设计师的方案。每套都说明观众会看到什么、为什么可信、关键元素如何安排、用什么视觉手段表达。第二次问同一道题时，程序读取已经走过的路径，优先寻找新的角度。给定的事实撑不起某个方向时，系统可以少交稿，会列出原因。

**[当前设计与实现](DESIGN.md)** 汇总观察、归纳、检索、创意分工、盲读、交稿与反馈。默认进入第六版，旧流程保留用于恢复旧稿和复核原始实验。Git 只保存程序和文字资料，原图、示范图和逐图还原词保留在本机。

[验收说明](docs/acceptance.md)列出了上线范围、费用和已验证结果。可直接进入[工作台](http://127.0.0.1:3395/think)，先看样稿、免费分步或明确选择付费生成。两版历史分开，均不使用本地模型。

## 独立仓库

可在主项目的同级目录单独克隆。使用主项目时也能按需初始化 `image-collection` 子模块，取得它指定的版本。两种方式选一个即可。服务从本仓库读取配置。

```sh
git clone https://github.com/yangzq12/image-collection.git
cd image-collection
```

下列命令从本仓库根目录执行。首次克隆先看[新克隆与依赖](#新克隆与依赖)。没有本机图库和模型密钥也能启动、查方法、分步填写、复核文字和导出稿件。

## 从哪里开始

| 想完成的事 | 打开 |
| --- | --- |
| 输入需求、查看完整样例或写一套思路 | [想画面](http://127.0.0.1:3395/think) |
| 一稳两奇、逐稿盲读、修改和匿名优选 | [第六版工作台](http://127.0.0.1:3395/think#six) · [第六版记录](http://127.0.0.1:3395/think#six/recent) |
| 对照原版的四步写作与示范 | [原版写作](http://127.0.0.1:3395/think#create) |
| 看取餐窗两版成图，核对为什么漏了通勤场景 | [早餐取餐对照](http://127.0.0.1:3395/think#six/breakfast/2) |
| 看说明题如何从交卡、挑书排到出口 | [图书交换日](http://127.0.0.1:3395/think#six/exchange/1) |
| 分别按稳妥和出挑选图，查看 20 对修订及个人偏好 | [成图对照](http://127.0.0.1:3395/think#compare) |
| 不走自动接口，核对两条原始思路如何做成海报 | [还书海报样例](http://127.0.0.1:3395/think#demo/1) |
| 对照同一道题的两次提问、六个画面和两张成图 | [修伞招贴](http://127.0.0.1:3395/think#repeat) |
| 用整段需求检索做法、对照适用词与旧例、下载参考清单 | [按需求找方法](http://127.0.0.1:3395/think#lookup) |
| 按创意、元素、表现查方法，收藏真实案例 | [学方法](http://127.0.0.1:3395/think#methods) |
| 对照新观察、复核提案和漏检的题 | [新方法复核](http://127.0.0.1:3395/think#learning) |
| 了解为什么派这个岗位、看搭配和状态 | [岗位与连接](http://127.0.0.1:3395/think#network) |
| 查看原版稿件、采纳或撤销评价 | [我的记录](http://127.0.0.1:3395/think#history) |
| 选出更愿意使用的成图，核对文字试验 | [盲选实验](http://127.0.0.1:3395/think#study) |
| 查第一代的 2,127 条观察记录与 64 张做法卡 | [观察库](http://127.0.0.1:3395/library) |
| 管理已有图片和标签 | [原图片集](http://127.0.0.1:3395/) |

同一服务实例的稿件、历史和采纳情况由使用者共享。收藏和匿名看图编号保存在浏览器里。第一次访问可以先看完整样例、学方法或使用观察库，不消耗模型额度。

## 选一稿交付

在成稿上点「对照画面」，先看每一条发生了什么，再回到选中的方案看元素和表现。写过同题时，当前的对照表也能查看写作时带入的最多九条旧画面。着色处只表示原句相同。动作相同而措辞不同的稿件要另行判断。

「我的记录」里同题交稿两轮以上，可以点「同题 N 轮」。按创意岗位筛选，只看画面或留着文案和方法，再导出当前页。每页八轮，按交稿时间从早到晚排列。点开任一稿可查看当时的决定和上场分数。「再想一次」只预填题目，仍需选择写作方式并提交。示范稿不进入实际记忆。

交稿前，优先核实上版文字、数字和资料。系统会列出部分新增数值、承诺及笼统物件的原句。提醒不做事实裁决。导出全部会附带核对项和旧稿中相同的短句，复制制作说明只取所选稿的原文，保留该稿已有的发布前核对。

在某一稿上点「修订这一稿」试改画面、主文案、元素、表现或成图比例。修改暂存在当前浏览器标签页，关页前请下载。按「核对并预览」才把编辑内容交给知识库服务，服务从原稿合成制作说明，不写历史、不转给模型。能逐字定位的旧标题可按提示同步，分行、笔画和图形关系请逐一确认。纯文本只含本条制作说明，校样单还包括核对提示。修订不会替换已展示的成图。

## 在现有机器启动

```sh
./web/start.sh
python3 -IB web/manage.py check
python3 -IB web/manage.py status
```

第一次启动自动生成 `data/password.txt`，登录用户名可填 `gallery`，密码只在服务器本机读取。当前网页默认监听 3395 端口，仅用于可信网络。只在本机使用时以 `GALLERY_HOST=127.0.0.1 ./web/start.sh` 启动。原生服务使用 HTTP。跨网络访问请使用受控的 HTTPS 入口，保留原始 Host。不要将两个本机 MCP 端口直接对外开放。

```sh
# 只重载一个组件，名称可以为 web、think、library
python3 -IB web/manage.py restart --name think
# 检查或停止隔离的预发布实例
python3 -IB web/manage.py start --staging
python3 -IB web/manage.py check --staging
python3 -IB web/manage.py stop --staging
# 停止正式实例
./web/stop.sh
```

管理命令核对进程号、工作目录和脚本，不会接管其他项目的进程。服务启动后在后台运行，不安装开机自启。「想画面」的网页、脚本和样式随进程一起载入，修改后重载 web。预发布的网页地址是 `http://127.0.0.1:13395/think`，另用 13396、13397 两个端口和独立的会话、反馈、看图票库。它与正式实例共用接口额度与缓存。

## 新克隆与依赖

在 Linux、Python 3.14 环境执行。首次安装依赖需访问软件包源。运行服务和离线测试都不需要模型权重。检索只用字词、条件和统计，自动写作只走 97API 的 `gpt-6.1-sol` 文本接口，没有其他模型或生图渠道回退。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -IB think/build.py check
.venv/bin/python -IB think/example.py check
.venv/bin/python -IB think/lookup_data.py check
.venv/bin/python -IB think/lookup_eval.py check
.venv/bin/python -IB -m unittest discover -s think -p 'test*.py'
.venv/bin/python -IB think/evidence.py check
.venv/bin/python -IB think/picture_audit.py scores
GALLERY_HOST=127.0.0.1 ./web/start.sh
python3 -IB web/manage.py check
```

网页会自动识别本机有哪些媒体。无图时可查 96 条方法、文字观察、旧稿和实际制作指令，成图对照页显示文字说明与评分。完整站点另行恢复[媒体包](docs/collection.md)和[私有资料](docs/recovery.md)。密钥、逐图还原词、原图、临时采集清单、盲选图片、示范图、研究图片、个人选择、付费缓存和运行数据库都不进 Git。

推送前执行 `python3 -IB scripts/check_source.py` 可检查暂存区与本地分支、标签中的历史对象。仍需人工复查改动。请勿把旧版含图历史推到远端。

### 文本调用与费用

要使用自动写作，在仓库内按 `.env.example` 配置 `.env`，文件权限设为 `0600`。已有配置不要覆盖。自动模式会把需求、必要的文字知识和已交的相关内容发给服务商，不发案例原图。原版三稿通常包括一次审题、一次创意、三次元素、三次表现。校验失败仅修正有问题的任务。同题复问整组放弃时，可能多一次不带示例的创意尝试。

本阶段开发、试验和线上使用共用 3 美元估算上限。向渠道提交前先预留，返回后按 token 估算，响应无法确认时保留预留。数值以渠道账单为准。达到上限后可继续查库和分步填写。停止任务不会撤回已经发出的请求。迁移时保留 `data/think/calls.jsonl`、`data/think/cache/`、`data/think/state.sqlite3` 与 `data/think/state.trial.sqlite3`，避免重复花费和丢失历史。不要用删除流水的方式恢复额度。

### 在网页上分步填写

首页的「免费分步」按[第六版协议](docs/trial.md)给出本轮任务和表单，逐稿盲读，并在必要时要求编辑和复核。点击「切换到原版写作」会带上原题和稿数。原版点「分步写作」，依次填写审题、创意、元素、表现四步。以下说明针对原版表单。

1. 「逐项填写」里按中文说明填表，核对候选方法的适用条件，说明为什么采用或为什么不用。创意缺乏依据可以放弃该方向。
2. 「交给智能体」里可以复制或下载本步的完整任务。本题参考不含原图。勾选全部在用方法会附加更长的文字材料，只有本步派定的候选编号才能用来交稿。将已有智能体返回的 JSON 贴回，点击校验。
3. 未提交的表单和粘贴区分别在当前浏览器标签页暂存。提交后可从「我的记录」恢复，或把会话号交给 MCP 的 `think_step`。自动任务失败或停止后也可点「分步接手」。不要同时在两个地方编辑同一步。
4. [还书海报实例](http://127.0.0.1:3395/think#demo/1)是按这一流程填写的。书签和投书口、通勤者手里的汤盒是两种画面。可以查看实际的内置生图指令、原件和待核实之处。该实例不计入任何正式考试或匿名票。

分步页不会自动向模型转交资料。自行复制到其他服务前请核对其中的需求、示例和旧稿。外部智能体的费用由该服务决定。

### 接入智能体

| 服务 | Streamable HTTP | stdio 启动脚本 |
| --- | --- | --- |
| 图片思路 | `http://127.0.0.1:3397/mcp` | `think/serve.py` |
| 第一代检索 | `http://127.0.0.1:3396/mcp` | `observe/serve.py` |

使用 stdio 时，将命令设成仓库内 `.venv/bin/python` 的绝对路径。参数依次为 `-IB` 和对应脚本的绝对路径，不传端口。两种接入方式共用同一个实例的状态。

- `think(topic, n=3)` 自动出稿。`n` 取 1 至 3，题目不超过 800 字。输出有依据、画面、主文案、元素、表现和制作说明。
- `think_search(topic, n=3, layer="", prioritize=False)` 按层找适用方法。不收费，不建会话。可按创意、元素、表现限定范围。[使用说明与检索验证](docs/retrieval.md)。
- `think_open(topic, n=3)` 创建分步任务，返回 `session`、`stage`、`tasks`。每个任务有 `id`、`rules`、`input` 和 `schema`。
- `think_step(session, answers)` 的 `answers` 是 JSON 字符串，解析为按任务 id 索引的对象。按提示补齐当前步，直到 `done` 为真。只传 `session` 可以查进度，或接手失败和已停止的自动任务。分步服务自身不会请求付费模型。
- `think_feedback(idea, good)` 使用返回的思路编号，传 `true` 采纳、`false` 放弃、`null` 撤销。每稿保留一票，可以改票。
- `think_v6`、`think_v6_step`、`think_v6_select` 使用独立试用记录。默认免费，第二轮盲读和核对须用返回的 `revision`。[第六版完整协议](docs/trial.md)。
- `find_ways(need)` 对照第一代资料按字词检索，返回可尝试的表达办法。通知和步骤类题目可以直说。

## 复查线上学习

```sh
.venv/bin/python -IB think/review.py status
.venv/bin/python -IB think/review.py verify
.venv/bin/python -IB think/review.py --trial status
.venv/bin/python -IB think/review.py --trial verify
.venv/bin/python -IB think/review.py inspect C01
.venv/bin/python -IB think/review.py links
.venv/bin/python -IB think/review.py changes
```

加 `--trial` 只处理试用库。按协议和任务类型列出各阶段匿名计数，含初次通过、退改、改后通过、交付及实际采用。两类都有交付的题单列稳与奇。空表表示目前没有完成记录。查询在只读快照上完成。`verify` 按每条已完成的路径和最终评价独立重算使用、条件检查、采纳与放弃。发现差异会报错，不修改历史。管理操作只在服务器本机提供，须按实际依据填写原因。

| 行为 | 命令格式 |
| --- | --- |
| 暂停方法用于新稿 | `think/review.py pause 编号 --reason "复核依据"` |
| 手动恢复使用，覆盖自动判定 | `think/review.py resume 编号 --reason "复核依据"` |
| 取消人工设定，重新遵循自动规则 | `think/review.py auto 编号 --reason "复核依据"` |

执行时在命令前加 `.venv/bin/python -IB`。评价至少 6 次且采纳率不足三成，或检查适用条件至少 8 次却从未入稿，方法会自动暂停。两类用途各有至少 6 份评价，且一类采纳率不低于七成、另一类不足三成时，状态报告提请复核。不会据此直接改写知识或新建岗位。

## 备份和迁移

执行 `.venv/bin/python -IB think/backup.py create --gallery` 在本机私有目录保存运行资料和旧网页引用的原图库。媒体、程序和凭据另行保管。详见[快照、整站恢复演练及切换说明](docs/recovery.md)。请勿分享私有包。

## 离线图文手册

先按[媒体迁移](docs/collection.md)恢复 `web` 或 `all` 范围。输出的 HTML 和 PDF 包含原图，只在源码目录之外保管。

执行 `.venv/bin/python -IB think/fieldbook.py /tmp/image-collection.html`，输出文件须为新路径。可在浏览器直接打开，在断网环境查看四题七图、下载原图、读实际指令、按字词查 96 条方法和复核范围。运行 `node web/test-fieldbook.cjs /tmp/image-collection.html` 进行断网浏览测试。手册不含账号、历史、案例库原图或付费调用。要生成五页打印版，使用浏览器测试所需的 Playwright 运行 `node web/print-fieldbook.cjs /tmp/image-collection.html /tmp/image-collection.pdf`。只对本仓库生成的手册执行该命令。

## 继续学图

[抽样和复核流程](docs/learning.md)说明如何在隔离环境继续学图。当前两轮 80 张图共保留 57 个要点，形成 10 条待验证提案和 3 条待补图提案。运行 `.venv/bin/python -IB think/learn.py check` 重算抽样、证据与检索排名。提案没有改变正式派工。

## 试验和开发记录

- [原方案和第六版研究建议](docs/think-plan.md)与[逐轮实施记录](docs/think-log.md)说明为什么保留 16 个岗位、90 条方法和四步写作。第一代方案和当时的实验记录保存在 [knowledge-plan.md](docs/knowledge-plan.md)、[observation-design.md](docs/observation-design.md) 和 [observation-log.md](docs/observation-log.md)。
- 文字试验使用[预登记协议](docs/think-exam.md)。[结果与原票](docs/think-results.md)区分正式新题、留存题、开发题和复问。`needs-final-2.json` 已使用，今后不能作为未见新题。
- [选岗复盘](docs/routing.md)分开计算早期 358 条主意的盲选与 12 道开发题的实际出场，穷举 120 种同分顺序。
- [成图对照](docs/think-images.md)使用六组开发题。建议在盲选页先投票再看[实际指令和制作复核](docs/think-prompts.md)。每个浏览器每题只记第一次选择。查看 `.venv/bin/python -IB think/showcase.py votes` 可核对票数。
- 完整站点可运行 `.venv/bin/python -IB web/verify-images.py`，检查登录、试用资料和 117 张图，全部只读。
- 浏览器检查先在 `web/` 内执行 `npm ci` 和 `npx playwright install chromium`。预发布实例启动后，无图克隆在 `web/` 内运行 `npm run test:text`。完整图库环境运行 `npm test`，`npm run test:live` 只读验证正式实例，`npm run test:guide` 单独验证手写交稿。`--study` 会向预发布库写入测试选择，禁止用于正式实例。
- `.venv/bin/python -IB web/test-guide.py` 使用已安装的浏览器，在临时端口重放还书、修伞、试用创意和说明图的分步提交。它显式禁用自动写作，单独创建临时数据库，不需要运行中的正式实例。
- [数据目录和历史采集说明](docs/collection.md)说明哪些旧资料仍在使用。第一代实验脚本仅作历史留存，不参与当前网页、MCP、重建或测试。
