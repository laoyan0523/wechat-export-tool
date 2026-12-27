# 贡献指南

欢迎提交可复现的问题、兼容性修复和文档改进。请使用虚构数据，勿提交真实账号名称、文章、访问链接、截图或登录资料。保持人工扫码和验证流程，遇到权限限制时停止操作。

## 快速定位

| 文件 | 职责 |
| --- | --- |
| `wechat.py`、`settings.py` | CLI、目录隔离、任务锁和 EGO Lite 调度 |
| `browser/` | 本地浏览器任务、发表记录扫描、文章与图片读取、页面核对 |
| `store.py` | 分页检查点、目录合并、内容版本和待办 |
| `render.py`、`templates/` | 正文清理、图片落盘、Markdown 复核和离线页面 |
| `library.py`、`localqa.py` | 检索目录、清单、完整性检查和归档 ZIP |
| `demo.py`、`tests/` | 纯虚构离线样本和回归测试 |

## 本地验证

按 [README](README.md) 安装 Python 依赖和 Pandoc。JavaScript 测试另需 Node.js 22。以下检查不登录微信，也不会启动浏览器。

```sh
.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_catalog.mjs
./wechat demo
.venv/bin/python tools/package_source.py
```

修改断点或增量逻辑时，至少覆盖一次中断后重跑、重复输入或旧版数据兼容的情况。浏览器测试使用内存中的虚构对象。提交时说明实际验证范围，区分模拟测试与真实账号测试。

## 制作源码包

1. 新增公开文件时，同步更新 `tools/package_source.py` 中的 `SOURCE_FILES`。不要改成递归打包整个目录。
2. 核对 `git status --short`、变更内容及已有历史。检查有无个人姓名、邮箱、账号标识、后台链接和凭据。
3. 运行上面的检查，执行 `unzip -l dist/wechat-export-tool-source.zip` 核对文件清单。解压到空目录后再次运行离线示例。
4. 仅分发经过检查的源码包。`exports/` 中的 ZIP 是文章备份。源码包与文章备份应始终分开存放。

提交的项目代码和文档沿用仓库的 [MIT 许可](LICENSE)。
