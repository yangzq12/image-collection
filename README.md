# 图片知识库

在[开始创作](http://127.0.0.1:3395/)写一句「给这款咖啡做张海报」，放上一张产品照，或者直接粘贴现成的介绍。系统会整理资料，从图库找依据，让不同岗位提出并核对画面思路。可以到这里拿走制作说明，也可以继续生成图片。

| 想做什么 | 怎么做 |
| --- | --- |
| 先体验 | 打开[咖啡海报](http://127.0.0.1:3395/#example)或[旧书交换会](http://127.0.0.1:3395/#example/book)，选「从头看」。已安装示例的站点可直接回看，演示不调用模型。 |
| 开始自己的题目 | 一句话、一张照片或一段介绍任选其一。可以组合输入，最多三张照片，第一张为主。画幅可自动选择。默认比较两个方向，可选一至三个。 |
| 看思路怎么产生 | 点「生成图片思路」。在分工图里选岗位，查看收到的资料、引用的方法、做出的决定和独立读者的反馈。切换或对比方向，查看推荐理由。 |
| 拿到图片 | 选择满意的思路，点「生成这张图」。也可在开始前勾选「同时生成推荐图」。生成后可对照素材、看校对建议、在图上修改和下载 PNG。 |
| 继续制作 | 在[我的方案](http://127.0.0.1:3395/#plans)找回结果、查看创作记录。选「采用并编辑」可继续写，也可以从[手动编写](http://127.0.0.1:3395/#plan/new)开始，直接把自己的画面描述变成图片。 |

有些题目只需把信息讲清楚。例如咖啡价目表可以直接进入图形标注和构图版式。方案中的推测和待确认事项需要人核实，发布前请逐字检查产品名称、价格、活动信息、包装细节和实际画幅。[设计说明](DESIGN.md)介绍选岗、提炼方法、反馈和数据边界。

## 查图和整理知识

- 在[灵感图库](http://127.0.0.1:3395/#home)按 `/` 搜索，按回车打开第一条。试试「咖啡，不要出现价格和优惠」。排除条件只检查文字记录。按左右键翻图，返回时保留筛选和位置。
- 打开[让热气跳一支舞](http://127.0.0.1:3395/#photo/pitt/ef5e548996aaeb4f)，查看蒸汽如何表现活力。可以写观察、收藏，或点「加入方案」。
- 在[设计方法](http://127.0.0.1:3395/#methods)查看原理和适用条件。发现两张不同主体的图用了同一种做法，可选这两张图提炼新方法。收录后，方法和案例可以互相打开。
- 在[我的收藏](http://127.0.0.1:3395/#saved)点「选用收藏」，可以跨分类勾选图片和方法，一起放进方案。

**区分两种上传。** 创作输入区的照片只属于当前浏览器的方案空间。「已有照片」可重复选用，也能删除尚未用于方案或历史记录的照片。图库的「上传图片」会将图片和介绍放进站内共享资料。请只上传有权使用的素材。

## 部署

在 Linux 上使用 Python 3.11 或更高版本。网页直接由同一进程提供，不需要前端构建。以下命令从独立仓库运行。

```sh
git clone --single-branch --branch unified-platform https://github.com/yangzq12/image-collection.git
cd image-collection
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./web/start.sh
python3 -IB web/manage.py check
```

网页无需账号或密码。默认监听 `0.0.0.0:3395`，请仅用于可信内网。能访问站点的人可以查看共享图库、添加知识，启用生成后也能使用服务端 ChatGPT 的额度。仅在本机使用时用 `GALLERY_HOST=127.0.0.1 ./web/start.sh` 启动。不要直接向公网开放站点或转发 `/mcp`。

需要生成时，确保运行服务的系统用户已安装官方 Codex CLI，`codex login status` 显示已用 ChatGPT 登录。尚未登录时运行 `codex login` 并选择 ChatGPT。服务调用 [Codex App Server](https://learn.chatgpt.com/docs/app-server)，已验证 CLI 0.177.3。生图还需该账号提供内置生图能力。无需配置 API 密钥。可用 `THINK_DISABLE_CODEX=1 ./web/start.sh` 关闭全部模型调用。

```sh
python3 -IB web/manage.py status
python3 -IB web/manage.py restart
./web/stop.sh
```

启动器会检查首页直达、页面资源、数据库、检索和可用的缩略图。停止前核实服务进程和端口，有生成任务时先等任务结束或在方案中停止。运行日志在 `data/platform.log`。

## 数据与备份

仓库包含 2,127 条文字观察、96 条设计方法及其关联。裸克隆可以检索文字、编辑方案、上传自有图片。现有部署另外读取 100 张本机素材。图片、逐图还原提示词、站内新增内容和示例图包均留在本机。

| 本机路径 | 内容 |
| --- | --- |
| `library/`、`data/observe/thumbs/` | 文字观察对应的原图及缩略图 |
| `images/`、`thumbs/`、`data/pictures.json`、`data/marks.json` | 本机补充素材及其标记 |
| `data/observe/restore-prompts.json` | 站内按需查看的还原提示词 |
| `data/collection/` | 站内上传的图片与缩略图 |
| `data/think/platform.sqlite3` | 笔记、本站方法、方案、私有素材、岗位记录、成图与采纳 |
| `data/think/showcase/` | 可选的示例记录、素材、缩略图与成图，随本机快照迁移 |

图库、观察笔记和方法由站内共用。收藏、个人偏好和临时草稿留在浏览器。保存的方案在服务器上，通过当前地址的浏览器 Cookie 自动找回。共用一个浏览器配置的人会看到相同内容。更换设备、清除网站数据或 Cookie 失效后无法直接找回，请提前导出重要方案。禁用 Cookie 时仍可检索和导出文字，上传、写观察、保存、分享和生成需要浏览器允许站点使用 Cookie。

在「我的方案」可以搜索已保存的方案和未保存的文字。打开方案再返回，会保留搜索词和浏览位置。新建方案会保留之前的草稿。如果只清除了 Cookie，浏览器里还留着未保存的修改，可以点「打开本机草稿」另存。清空全部网站数据后，本机草稿也会消失。

方案卡片会标出已分享的版本。归档会取消现有分享，恢复后需重新生成链接。

「导出与分享」会检查画幅、文案和未在需求中出现的数据。点击提醒中的引用可回到对应字段。复制说明只取制作文字，下载文本还会包含方法做法和参考链接。需要图文一起交付时点打印图标，或用浏览器打印为 PDF。

点击「导出与分享」里的「分享」可以生成只读链接。分享只含当时的制作文字与共享案例、方法引用，私有素材照片和成图需自行交付。只有明确更新分享才会替换已分享的文字。取消分享或归档会使原链接失效，接收者已保存的副本会保留。

```sh
.venv/bin/python -IB scripts/snapshot.py create
.venv/bin/python -IB scripts/snapshot.py create --media
.venv/bin/python -IB scripts/snapshot.py check /path/to/platform.zip
.venv/bin/python -IB scripts/snapshot.py restore /path/to/platform.zip /path/to/new-directory
```

默认快照保存在 `data/think/private/`，含上传图片、数据库、示例、补充素材清单与还原词。已有的历史记录文件也会随快照保存。`--media` 另含现用图库的原图和缩略图，需要本机媒体齐全。快照未加密，请存入受控目录。Codex 的登录状态、客户端另存的原图和浏览器数据不在站点快照内。

恢复命令只写到尚不存在的目录。换机时先在新机器克隆代码，保持服务未启动，将校验后的恢复目录内容并入全新仓库，按需登录 Codex，再启动检查。仅恢复服务器文件无法迁移浏览器 Cookie。

## 创作和智能体

检索、编辑、查看示例、翻阅记录、选稿和导出均可离线使用图库。发起生成时，服务将这份需求、已有介绍、选择的素材及相关案例文字和方法按岗位所需交给云端 Codex。绘图使用 Codex 的内置生图工具，修改时还会附上选中的旧图。成图后另一个岗位对照实图进行校对。

每次创作可能有多次请求，会消耗服务端 ChatGPT 额度。服务不启用本地模型，不读取第三方 API 密钥，也不会在用量不足时自动切换服务。关掉网页后已经提交的任务会继续。需要中断时在创作过程里点停止。中断后已交付的岗位成果会保留，继续或重新生图需用户确认。

智能体可以从同一台机器连接 `http://127.0.0.1:3395/mcp`，也可以按需运行 `.venv/bin/python -IB think/agent.py` 使用标准输入输出。两者共用业务逻辑和数据。仅向可信的客户端开放工具，客户端可以读站内文字、记录采纳并保存方案。

| 工具 | 作用 |
| --- | --- |
| `find_references`、`open_reference` | 按需求找图片和方法，或按编号打开文字依据 |
| `think` | 默认返回分步任务，可传画幅参数 `ratio`。仅在用户明确授权后传 `codex=true` 启动文字岗位 |
| `think_step` | 读取或提交步骤。提交时带回 `session`、`revision` 和答案 JSON 字符串 `answers` |
| `think_select` | 记录采纳的原始稿件编号，传 0 撤销 |
| `save_plan` | 保存指定方案，返回可查看和另存的只读路径 |

## 验证

```sh
.venv/bin/python -IB -m unittest discover -s think
.venv/bin/python -IB think/review.py verify
python3 -IB scripts/check_source.py
```

浏览器检查使用 Node.js 和 Playwright。预发布服务只绑定本机的 13395 端口，使用独立数据库和上传目录，强制关闭 Codex。普通验收会在预发布目录写入测试资料。没有本机图包时，使用 `npm --prefix web run test:text`。

```sh
npm ci --prefix web
web/node_modules/.bin/playwright install chromium
./web/start.sh --staging
npm --prefix web test
npm --prefix web run test:writing
./web/stop.sh --staging
```

`test:writing` 在临时目录和独立端口中用固定样本检查素材隔离、分工图、取消和续写、选稿、生图、校对与修改，无需真实模型。

对已上线且装有本机图库的服务，使用 `npm --prefix web run test:live`。它只在临时浏览器中操作，服务端仅做读取与预览。
