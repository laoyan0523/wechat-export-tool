# WeChat Export Tool · 微信公众号历史文章导出工具

把自己管理的微信公众号历史文章保存到本地。打开 `index.html` 就能搜索标题和正文、按年份筛选、阅读离线文章，也可以直接用 Markdown 和图片做后续整理。

项目支持按页记录扫描进度、按文章续传、增量更新、文件校验和归档打包。每个账号有独立的目录。本文用虚构账号「纸舟实验室」演示。

## 先跑一个离线示例

推荐 macOS、Python 3.12 或更新版本和 Pandoc。命令行使用 POSIX 文件锁，尚未适配 Windows。先确保 `python3 --version` 和 `pandoc --version` 都能执行。在使用 Homebrew 的 Mac 上可用 `brew install python pandoc` 安装。

克隆仓库后进入项目目录。如果已经下载并解压源码包，直接进入解压目录，从创建虚拟环境开始。

```sh
git clone https://github.com/laoyan0523/wechat-export-tool.git
cd wechat-export-tool
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./wechat demo
```

如果解压软件没有保留可执行权限，请运行 `chmod +x wechat`，或用 `.venv/bin/python wechat.py demo`。安装好依赖后，演示不需要联网、浏览器或微信账号。

打开 `exports/demo/index.html`，搜索「涟漪」，可以找到一篇带插图的文章。切到 2024 年能看到一条文字消息。第三条记录没有正文，保留在 `gaps.csv` 里。演示会同时生成 `exports/demo.zip`。示例中的原文地址是不可访问的占位地址。

## 归档自己的公众号

实际读取需单独安装并运行 **EGO Lite**，确保终端能找到 `ego-browser`，且 `ego-browser skill` 能输出使用指南。项目不分发 EGO Lite。仅在你有权备份该账号且平台允许相应操作时使用。项目依赖微信公众平台中文网页版的「发表记录」页面，界面变化可能导致读取失败。

### 1. 配置账号并试读

```sh
./wechat init
./wechat full --limit 10 --workers 1
```

按提示输入后台显示的公众号完整名称。扫码登录和页面验证都在 EGO Lite 内由本人完成。提示需要本人操作时，完成后重跑刚才的命令。若平台提示访问过于频繁，请先停止，等限制解除后再继续。

`--limit 10` 限制本轮下载的图文数量，首次仍会扫描整个目录。文字消息来自列表，会直接写入本地。剩余待办会导致退出码为 1，可用 `./wechat status` 查看。打开 `exports/main/index.html` 检查试读结果。

### 2. 补齐、校验、打包

```sh
./wechat resume
./wechat verify
./wechat pack
```

中断后再次运行 `resume`。它会接续未完成的全量扫描，检查已有素材，重试未完成或损坏的记录。`pack` 会先校验当前文库，再生成 `exports/main.zip`。该文件包含个人文章和图片，**请勿作为软件源码发布**。

### 3. 日常更新

```sh
./wechat update --zip
```

从最新一页开始，连续两页只见已知记录或到达末页后停止翻页，合并本次发现的记录并补齐待办。增量更新保留未重新遇到的旧记录。增量扫描中断后重新运行 `update`。若怀疑早年文章有静默修改，先备份旧目录，再使用 `full --refresh`。

| 命令 | 适用场景 |
| --- | --- |
| `./wechat scan` | 只扫描目录，支持接续尚未完成的全量扫描 |
| `./wechat full` | 从第一页重扫当前后台目录，复用校验通过的已存素材 |
| `./wechat resume --limit 20` | 补齐最多 20 条待下载图文 |
| `./wechat status` | 查看扫描进度、条目分类与待办 |
| `./wechat build --rebuild` | 从已保存的原始素材离线重建文库 |
| `./wechat verify` | 比对目录、本地正文、图片顺序和文件校验值 |
| `./wechat check-browser` | 用 EGO Lite 检查本地页面显示、图片解码和外部资源请求 |
| `./wechat full --refresh` | 全量重扫并重新请求所有可访问的图文，耗时和请求数较多 |

`--workers` 控制下载用的 EGO 标签页数量，可选 1 到 3，默认 2。退出码 0 表示命令完成，1 表示有待办、需复核或执行失败，2 表示需要本人操作或参数无效，130 表示用户中断。校验通过仅说明已生成的文件通过检查，仍需查看例外清单。

### 多账号

默认别名为 `main`。可以给另一个账号指定新的目录别名。别名以小写字母或数字开头，可含小写字母、数字、短横线和下划线，最长 40 位。`demo` 为演示保留。

```sh
export WX_ARCHIVE_PROFILE=studio
./wechat init
./wechat full
unset WX_ARCHIVE_PROFILE
```

在同一终端中设置别名后，后续命令沿用此别名，取消后回到 `main`。切换前请核对 EGO Lite 的登录账号。各目录有独立锁和缓存，浏览器登录状态可能共享，请依次运行。`init` 不会覆盖已有账号。

## 保存了什么

| 位置 | 内容 |
| --- | --- |
| `exports/main/index.html` | 可离线搜索、筛选、排序的文库 |
| `exports/main/年份/日期_标识/` | `article.html`、`article.md`、`meta.json` 和本地图片 |
| `exports/main/articles.csv` | 包含组内序号、原文地址、归档状态、相对路径的完整清单 |
| `exports/main/gaps.csv` | 待处理、无法查看、已删除、依赖在线组件等记录 |
| `exports/main/report.md` | 数量、年份分布、例外和校验口径 |
| `.archive/main/` | 私有账号配置、目录快照、下载素材和断点，续传需要保留 |

归档 ZIP 适合离线阅读。迁移或恢复增量更新时，还要单独安全备份 `.archive/` 和 `exports/`，并在新机器上重装依赖。全量扫描按当前后台目录生成索引，以前保存但不再出现在后台的条目可能退出新索引和新 ZIP。

## 已知限制

- 按后台常见的每页 10 组校验非末页。同一组可以有多篇文章。遇到分页变化、重复条目或账号名称不匹配时，请停下核对。
- 无法恢复已删除或已失去查看权限的正文。视频、音频、互动卡片等依赖微信的内容可能只保留原文入口。没有导出评论、阅读统计或粉丝信息。
- Markdown 通过 Pandoc 的 GFM 模式复核。复杂表格或排版可能保留部分 HTML。微信原文和外部链接需要联网。
- 姓名、标题、正文、图片、原文链接和后台快照都可能包含个人信息。发布问题前请阅读 [安全与隐私说明](SECURITY.md)。

## 参与开发与许可

参见 [贡献指南](CONTRIBUTING.md)。在项目目录执行 `python3 tools/package_source.py` 可生成仅含许可清单内源码的 `dist/wechat-export-tool-source.zip`。提交前仍需人工检查变更和压缩包内容。

项目代码及随附文档采用 [MIT 许可](LICENSE)，允许商用、修改和分发，须按许可保留版权和许可声明。第三方工具及依赖各自适用其许可。文章、图片和账号数据的权利归相应权利人所有。

本项目与微信官方无隶属关系。使用和分发前请核对[微信公众平台服务协议](https://mp.weixin.qq.com/cgi-bin/announce?action=getannouncement&key=1503979103&version=1&lang=zh_CN&platform=2)和[运营规范](https://mp.weixin.qq.com/mp/opshowpage?action=newoplaw)，尤其是自动化操作和第三方工具的使用条件。
