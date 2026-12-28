# 图片知识库

在一套工作区里浏览图片、归纳设计方法，再把参考和需求整理成可交给设计师的方案。[设计说明](DESIGN.md)解释了图片、方法、写作和反馈怎样连在一起。

| 入口 | 用法 |
| --- | --- |
| [灵感图库](http://127.0.0.1:3395/#home) | 输入关键词或整段需求，按表达方式、来源、画幅筛选。打开一张图查看原图、证据、方法和相似图片。 |
| [设计方法](http://127.0.0.1:3395/#methods) | 先看方法为什么有效，再看使用条件和例证。选中两张不同主体的图片，可以提炼新方法。 |
| [我的收藏](http://127.0.0.1:3395/#saved) | 点爱心收藏。在「选用收藏」中跨分类勾选图片和方法，一次放进方案。 |
| [创作空间](http://127.0.0.1:3395/#plans) | 保存需求、参考图和方法，编写方案，检查文案与画幅，复制或下载制作说明。 |

例如，搜索「咖啡」，打开[让热气跳一支舞](http://127.0.0.1:3395/#photo/pitt/ef5e548996aaeb4f)，从画面看蒸汽如何表现活力。点「加入方案」，在设计需求里写清自己的主体、受众和已有事实。选择适用的方法，填写画面与文案，点「导出与分享」。整个过程无需模型或密钥。

上传时可拖放或粘贴一张图片，检查标题和预览后再加入共享图库。打开已有图片点「写观察」，可以补充自己的发现，不会改动别人的记录。观察和上传资料在内网共享，编辑权跟随浏览器。

在「我的收藏」勾选两张图，或在图中点「用这张图提炼」，核对两张图的主体与细节，再归纳做法和适用条件。未收录的文字暂存在本浏览器。收录后点击方法内的案例，可以对照原图和该方法的具体依据。

在图库按 `/` 搜索。例如输入「咖啡，不要出现价格和优惠」，也可以只写「不要出现价格」。排除条件只检查文字记录，仍需对照原图。翻页后打开图片，按左右方向键切换，返回时保留筛选和浏览位置。创作时，填写需求后即可看到相关图片和方法，手机上点「根据需求推荐」展开。选中的参考图会带来对应的方法。点「选方法」可以按名称、关键词或设计环节查找，优先显示收藏。只写需求即可保存或导出简报，写好主画面可导出制作说明。构图和核对项可按需展开。

选图框会先用当前需求找图。换词或切换收藏不会清空选择，点「完成」才应用修改。同一浏览器的多个标签页会同步收藏。在大图里取消收藏，可以按原顺序继续翻图，关闭后列表再更新。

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

直接打开 [图片知识库](http://127.0.0.1:3395/)，无需注册或登录。默认监听 `0.0.0.0:3395`，用于可信内网。能访问该地址的人可以读图库、打开还原词、补充共享知识，付费写作启用时也能确认使用站点额度。仅在本机使用时用 `GALLERY_HOST=127.0.0.1 ./web/start.sh` 启动。请勿将此服务直接暴露在公网或向外转发 `/mcp`。

```sh
python3 -IB web/manage.py status
python3 -IB web/manage.py restart
./web/stop.sh
```

启动器会检查首页直达、页面资源、数据库、检索和可用的缩略图。停止前核实服务进程和端口，有写作任务时先等任务结束或在方案中停止。运行日志在 `data/platform.log`。

## 数据与备份

仓库包含 2,127 条文字观察、96 条设计方法及其关联。裸克隆可以检索文字、编辑方案、上传自有图片。现有部署另外读取 100 张本机素材。图片、逐图还原提示词、站内新增内容和费用记录均留在本机。

| 本机路径 | 内容 |
| --- | --- |
| `library/`、`data/observe/thumbs/` | 文字观察对应的原图及缩略图 |
| `images/`、`thumbs/`、`data/pictures.json`、`data/marks.json` | 本机补充素材及其标记 |
| `data/observe/restore-prompts.json` | 站内按需查看的还原提示词 |
| `data/collection/` | 站内上传的图片与缩略图 |
| `data/think/platform.sqlite3` | 笔记、本站方法、方案、写作记录与采纳 |
| `data/think/calls.jsonl`、`data/think/cache/` | 97API 计费记录与响应缓存 |

图片、笔记和方法由站内共用。收藏、个人偏好和临时草稿留在浏览器。保存的方案在服务器上，通过当前地址的浏览器 Cookie 自动找回。共用一个浏览器配置的人会看到相同内容。更换设备、清除网站数据或 Cookie 失效后无法直接找回，请提前导出重要方案。禁用 Cookie 时仍可检索和导出文字，上传、写观察、保存、分享和写作需要浏览器允许站点使用 Cookie。

在创作空间可以搜索已保存的方案和未保存的文字。打开方案再返回，会保留搜索词和浏览位置。新建方案会保留之前的草稿。如果只清除了 Cookie，浏览器里还留着未保存的修改，可以点「打开本机草稿」另存。清空全部网站数据后，本机草稿也会消失。

方案卡片会标出已分享的版本。归档会取消现有分享，恢复后需重新生成链接。

「导出与分享」会检查画幅、文案和未在需求中出现的数据。点击提醒中的引用可回到对应字段。复制说明只取制作文字，下载文本还会包含方法做法和参考链接。需要图文一起交付时点打印图标，或用浏览器打印为 PDF。

点击「导出与分享」里的「分享」可以生成只读链接。只有明确更新分享才会替换已分享的文字。取消分享或归档会使原链接失效，接收者已保存的副本会保留。

```sh
.venv/bin/python -IB scripts/snapshot.py create
.venv/bin/python -IB scripts/snapshot.py create --media
.venv/bin/python -IB scripts/snapshot.py check /path/to/platform.zip
.venv/bin/python -IB scripts/snapshot.py restore /path/to/platform.zip /path/to/new-directory
```

默认快照保存在 `data/think/private/`，含上传图片、数据库、补充素材清单、还原词和费用记录。`--media` 另含现用图库的原图和缩略图，需要本机媒体齐全。快照未加密，请存入受控目录。另行保管 `.env`。

恢复命令只写到尚不存在的目录。换机时先在新机器克隆代码，保持服务未启动，将校验后的恢复目录内容并入全新仓库，补回可选配置，再启动检查。迁移时同步保留最新账本，避免用旧快照覆盖后续费用。

## 创作和智能体

手动编辑、检查、导出、检索、提炼方法均不调用模型。若需要自动写作，可将 `.env.example` 复制为权限 `600` 的 `.env`，填写 `API97_EXPERT_KEY`。仅支持 97API 的 `gpt-6.1-sol`。启动前设置 `THINK_DISABLE_PAID=1` 可以关闭付费写作。

网页在提交前显示需求、画幅、优先方法和共享预算。默认选一稿，最多可选三稿。写作按步骤发送文字，单次任务可能产生多笔费用。内置上限按账本累计估算为 3 美元，实际费用以服务商为准。额度不足会中止。断线或用量未确认时保留预留额，不会自动重发。平台不启动本地模型，不自动生图。

智能体可以从同一台机器连接 `http://127.0.0.1:3395/mcp`，也可以按需运行 `.venv/bin/python -IB think/agent.py` 使用标准输入输出。两者共用业务逻辑和数据。仅向可信的客户端开放工具，客户端可以读站内文字、记录采纳并保存方案。

| 工具 | 作用 |
| --- | --- |
| `find_references`、`open_reference` | 按需求找图片和方法，或按编号打开文字依据 |
| `think` | 默认返回分步任务，可传画幅参数 `ratio`。仅在用户明确授权后传 `paid=true` 自动写作 |
| `think_step` | 读取或提交步骤。提交时带回 `session`、`revision` 和答案 JSON 字符串 `answers` |
| `think_select` | 记录采纳的原始稿件编号，传 0 撤销 |
| `save_plan` | 保存指定方案，返回可查看和另存的只读路径 |

## 验证

```sh
.venv/bin/python -IB -m unittest discover -s think
.venv/bin/python -IB think/review.py verify
python3 -IB scripts/check_source.py
```

浏览器检查使用 Node.js 和 Playwright。预发布服务只绑定本机的 13395 端口，使用独立数据库和上传目录，强制关闭付费。普通验收会在预发布目录写入测试资料。没有本机图包时，使用 `npm --prefix web run test:text`。

```sh
npm ci --prefix web
web/node_modules/.bin/playwright install chromium
./web/start.sh --staging
npm --prefix web test
npm --prefix web run test:writing
./web/stop.sh --staging
```

`test:writing` 在临时目录和独立端口中用手写样本检查确认、取消、续写与选稿。它禁止请求模型服务，并检查临时账本无新增费用。

对已上线且装有本机图库的服务，使用 `npm --prefix web run test:live`。它只在临时浏览器中操作，服务端仅做读取与预览。
