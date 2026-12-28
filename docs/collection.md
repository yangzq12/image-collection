# 数据目录与历史采集

服务启动不扫描全量图库。第一代直接读 `data/observe/now.json` 指定的观察记录和做法卡。第二代读 `data/think/posts.json`、`items.json` 与 `links.json`，从需要的案例编号按需取图。没有接入本地模型。

| 目录 | 内容 | 迁移注意事项 |
| --- | --- | --- |
| `images/`、`thumbs/` | 图片集的入选 JPEG 与预览图 | 另带 `data/pictures.json` 和 `data/marks.json`。分类定义在 `taxonomy.json` |
| `library/<来源>/<编号前两位>/` | 能看清原有排版与细节的大图 | 图库完整目录很大，网页仅用到已入观察库的编号 |
| `data/observe/thumbs/<来源>/` | 观察记录对应的缩略图 | 也用于第二代首页、方法卡与图例 |
| `library/<来源>.jsonl` | 原数据集标题、描述和版式等清单 | 来源标签有误差，核对图片后再用于正式知识 |
| `data/observe/` | 观察文字和方法卡。`restore-prompts.json` 仅在本机供登录后的观察详情读取 | 还原词随 `--gallery` 私有快照迁移。旧实验样本、原始选图表和采集分片清单单独保管 |
| `web/examples/`、`web/study-assets/` | 7 张示范图、98 张成组比较图 | 图片从 `web` 或 `all` 媒体包恢复。文字稿与核对摘要在源代码里 |
| `data/think/seed/`、`data/think/learn/` | 旧卡归纳、学习批次、道理和图例 | 用 `think/build.py check` 核对。新做法应在独立分支复查 |
| `data/think/exam/holdout.json` | 首轮隔离的 64 张图 | 不与学习批次或举例混用 |
| `data/think/showcase/` | 十二张生成样图、选稿来源和盲选记录 | 选票单独存在 SQLite，原图的摘要须与制作记录一致 |
| `data/think/state.sqlite3` | 会话、任务、历史、评价与状态变更 | 运行中要使用 SQLite 快照，单独复制主文件可能漏掉未合并的写入 |
| `data/think/cache/`、`data/think/calls.jsonl` | 接口返回缓存与额度流水 | 含创作内容，按照私密运行资料保存。同一部署不能以空账本替代原流水 |
| `data/think/dev/` | 预发布服务、过程日志和隔离试验 | 不迁入生产会话和评分 |

## 历史资料

`scripts/mirror.py`、`scripts/shrink.py` 记录了原始数据集的镜像、校验与缩小方式。`datasets/` 中的整包不参与网页检索。`scripts/collect.py` 记录过一次筛图流程，重新运行会改变候选序号，令旧的 `data/picks.tsv` 失去对应关系。

京东海报最初以 `library/jd.jsonl` 里的十万条为清单，目录还有一批备用或重复的照片。`kind` 来自描述里的词，仅作粗分类。`group` 区分画面中文字多少。以往的审美分容易偏向食品、人物和深色画面，没有参与这一代的检索或学习门槛。

第一代的评审、向量与付费模型脚本仅作研究记录。线上进程不加载这些模型。`requirements-extra.txt` 仅供整理历史数据，部署只装 `requirements.txt`。早期采集依次通过 `scripts/fetch.sh`、`scripts/collect.py`、`scripts/sheet.py`、本机 `data/picks.tsv` 和 `scripts/build.py` 生成候选、选图表和入选图片。仅有源代码无法还原原始采集分片和入选图片，不要在现有资料上重跑。

## 按清单迁移媒体

需要在受控机器之间迁移图例和成图时，使用以下命令。归档只取 [Git 里的清单](media-index.json)所列文件，保留原始字节，不递归收集运行目录里的文件。

```sh
# 原机器核对全部 4,373 个文件，并写一个新的私有 ZIP
.venv/bin/python -IB think/media.py scan all
.venv/bin/python -IB think/media.py pack all data/think/delivery/media-all.zip

# 把包放到新机器，再从相同版本的独立仓库核验和导入
.venv/bin/python -IB think/media.py check all media-all.zip
.venv/bin/python -IB think/media.py restore all media-all.zip
.venv/bin/python -IB think/media.py scan all
.venv/bin/python -IB think/showcase.py check
```

| 范围 | 文件数 | 内容 |
| --- | ---: | --- |
| `methods` | 484 | 第二代引用的 242 张图及缩略图 |
| `library` | 4,254 | 全部 2,127 张观察库大图和缩略图，已含 methods |
| `showcase` | 14 | 十二张内置生成的样稿和两份制作清单 |
| `web` | 105 | 7 张示范图和 98 张研究图 |
| `legacy` | 4,268 | 旧版完整媒体包，含 library、showcase |
| `all` | 4,373 | library、showcase 和 web，共约 281 MiB |

已有旧包请用 `legacy` 校验，再用独立的 `web` 包补齐配图。将命令里的 `all` 换成对应范围即可制作小包。恢复前检查大小、摘要、路径和目标冲突，文件不同则整批停止，同一内容会跳过。默认还原到当前仓库，可用 `--to` 指定另一目录。原图片集的收藏和筛选、网页会话与投票、观察库历史试验的图片、接口账本和付费缓存均不在这些包内。生成的成图含模型补写的示意文字，实际发布前请看[制作核对](think-prompts.md)。
