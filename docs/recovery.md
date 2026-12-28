# 图片知识库的迁移与恢复

从独立仓库根目录执行以下命令。首次安装且只需要文字功能时，按 [README](../README.md) 启动即可。三类资料要分开管理。

| 资料 | 包含 | 不含 |
| --- | --- | --- |
| Git 仓库 | 代码、依赖清单、当前设计、文字方法、精简观察、匿名评测、核对摘要 | 图片、逐图还原词、用户记录和凭据 |
| `think/media.py` 生成的完整媒体包 | 2,127 张原图及对应缩略图、12 张盲选样稿、两份清单、7 张示范图和 98 张研究图，共 4,373 个文件 | 写作历史和用户选择 |
| `think/backup.py` 生成的私有资料包 | 原版及试用会话、稿件路径、采纳、暂停记录、看图票库、调用账本、缓存，可选旧网页实际使用的原图库、标记和逐图还原词 | 登录密码、API 密钥、原始上传包、实验中间文件、浏览器本地收藏、未提交表单和校样修改 |

私有资料包包含可能敏感的用户稿件和模型结果。它以文件权限限制访问，未另行加密。只在受控存储中保管，不能放进源码、网页、下载目录或公开网盘。当前创建的是同机快照，不能抵御整机或磁盘丢失。完整搬迁还需要分别保管凭据和用户自行上传、未导入的原始文件。

本版 `data/observe/library.json` 去除了每张图的 `restore_prompt`。文字核验按精简版固定摘要及冻结的题源执行。有 `data/observe/restore-prompts.json` 时，`think/evidence.py check` 还会在内存中拼回完整原始观察，逐字节核对最初封存的 SHA-256。历史考试输入、原票和提交标记没有改写。

## 生成完整备份

```sh
.venv/bin/python -IB think/review.py verify
.venv/bin/python -IB think/backup.py create --gallery
.venv/bin/python -IB think/media.py scan all
```

`create` 返回唯一文件名、整包 SHA256 和重算统计。私有包保存在 `data/think/private/`，目录权限 700，文件权限 600。去掉 `--gallery` 只保存第二代运行状态。密码和密钥都不会随包保存。原图库可选项只复制图片清单、标记和旧对比页实际引用的文件，不批量收集任意目录。

程序用 SQLite 在线快照归并尚在 WAL 中的记录。两个数据库分别保持事务一致，彼此没有跨库事务。对正在使用的缓存和账本采用非阻塞锁，有自动任务或占用时本次备份停止。迁移切换前需停止原站写入后重做最终快照，避免搬走过时的账本或登录后新增的记录。保留未确认预留，核对账本后才能恢复付费写作。

完整媒体包位于 `data/think/delivery/media-all.zip`。本版完整包包含网页示范与对照图。迁移旧的 4,268 项包需按[数据说明](collection.md)使用 `legacy` 再补 `web`。另打新包时选一个尚不存在的文件名。

```sh
.venv/bin/python -IB think/media.py check all data/think/delivery/media-all.zip
.venv/bin/python -IB think/media.py pack all data/think/delivery/media-next.zip
```

## 演练整站重装

先按仓库 README 安装 Python 依赖。加 `--browser` 还需在 `web/` 内按锁文件执行 `npm ci`，然后执行 `npx playwright install chromium`。命令中的文件名和摘要请换成上一步实际返回的值。摘要要从备份时单独保留的记录中读取。

```sh
archive=data/think/private/备份文件名.zip
checksum=备份时的整包摘要
.venv/bin/python -IB think/backup.py check "$archive" --sha256 "$checksum"
.venv/bin/python -IB think/drill.py "$archive" data/think/delivery/media-all.zip --sha256 "$checksum" --browser
```

演练从当前独立仓库的 Git 提交重新取源码，使用系统临时目录、新端口、新密码、禁用自动模型的环境和临时数据库。它验证整包摘要、逐文件清单、缓存与账本、数据库和评价计数、服务健康、观察库、复核、旧图片及新网页操作。逐一从登录入口取回 7 张示范图、98 张研究图、12 张盲选图并对照原件摘要。浏览器模式还从源码重建离线手册并断网打开。结束后关闭三项测试服务，清理该次临时目录。它只读取本机自己创建的可信备份。文件摘要只能检测内容变化。

## 在另一台机器恢复

1. 准备受控的新机器和对应版本的独立仓库，安装依赖，暂不启动新站。先验私有包摘要、来源和媒体包完整性，再选一个**尚不存在**的恢复目录。若需要保留 Git 历史，可先恢复私有资料，随后用独立仓库的 Git 工作树管理命令或备份的仓库副本部署代码。不要把运行资料提交。
2. 以下例子从一个已核实的代码仓库组装独立的可运行目录。`git archive` 只导出已跟踪文件。备份内的运行文件与源码清单分开，原始资料目录不受影响。

```sh
target=/受控父目录/image-collection-restored
.venv/bin/python -IB think/backup.py restore "$archive" --sha256 "$checksum" --to "$target"
git archive --format=tar HEAD | tar --keep-old-files -xf - -C "$target"
.venv/bin/python -IB think/media.py restore all data/think/delivery/media-all.zip --to "$target"
cd "$target"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -IB think/review.py verify
.venv/bin/python -IB think/review.py --trial verify
.venv/bin/python -IB think/media.py scan all
.venv/bin/python -IB think/learn.py check
.venv/bin/python -IB think/evidence.py check
GALLERY_HOST=127.0.0.1 ./web/start.sh
python3 -IB web/manage.py check
```

3. 首次启动会生成新的 `data/password.txt`。确认快照时间、最后一份交稿、评价状态、来源图和预算与预期一致，再按需配置原有凭据和受控访问地址。主站切换时只保留一个会产生付费请求的实例。两份独立的账本无法共同执行单一额度。
4. 保留原站及上版源码用于回退。切换后若有新写入，先将新站的账本、稿件和投票另作最新快照再决定如何回退。不要用旧账本覆盖新消费。

若恢复时提示基线摘要不同，请对照备份时的知识、岗位、连接与盲选展示清单。手工复制一个正在运行的 `.sqlite3` 主文件可能丢掉 WAL 里的提交记录。临时站点和当前目录都不会被恢复程序自动覆盖。
