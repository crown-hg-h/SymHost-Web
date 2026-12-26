# SymHost Web

在 Mac 上运行的单用户 AI 聊天工作台。用一个网页按项目查找 Codex、Claude Code 和 Antigravity 会话，在电脑或手机上继续对话。

**Codex 桌面端可以一直开着。** 选择「原会话」后，网页将消息交给持有会话的 Codex 客户端。两边使用同一个会话 ID，网页定时读取回复，也可以选择「新分支」单独继续。

![SymHost Web 工作台，使用虚构项目和示例消息](docs/workbench.png)

## 快速启动

面向 macOS，建议 Python 3.11 或更新版本。后端只用 Python 标准库，前端已附带 Markdown 解析器，无需 npm 构建。至少安装并登录一个要使用的 AI 客户端。

在克隆后的仓库根目录运行以下命令。

```bash
python3 server.py
```

打开 [本机工作台](http://127.0.0.1:8890/chat/)。按 `Ctrl+C` 停止服务。如果端口已被占用，可以用 `python3 server.py --port 8891`。默认工作目录为 `~/Library/Application Support/SymHost/projects`，首次启动时自动创建。

发送图片需要 `jpegtran`。使用 Homebrew 时可以运行 `brew install jpeg-turbo`，再用 `command -v jpegtran` 确认程序可用。

> **本机入口没有账号密码。** 服务只监听 127.0.0.1。能访问这个入口的人可以读取聊天、图片和项目目录，也可能向桌面客户端下达操作指令。请勿把 Python 端口直接映射到公网。

## 连接哪些客户端

| 客户端 | 数据来源与先决条件 | 发送方式 |
| --- | --- | --- |
| Codex | 本机 `~/.codex/sessions` 和 Codex CLI | 原会话排队、分支、独立只读对话 |
| Claude Code | `~/.claude/projects` 和已登录的 `claude` | 通过 CLI 恢复或新建会话，关闭工具和钩子 |
| Antigravity | `~/.gemini/antigravity`，发送另需 SymHost 网关和桌面端 | 通过 `127.0.0.1:8886/api/agy-native/` 发送，沿用桌面权限 |

Codex 会先查找 macOS ChatGPT 应用内置的 CLI，再查找 PATH。可以用环境变量指定可执行文件。

```bash
CODEX_BIN="$(command -v codex)" CLAUDE_BIN="$(command -v claude)" python3 server.py
```

工作台直接读取客户端日志，无需建立 SQLite 全文索引。云模型仍依赖客户端登录状态、网络和可用额度。Antigravity 网关离线时，部分会话仅可查看。若只使用 Codex 或 Claude，无需安装完整 SymHost。

## 常用操作

- **找项目** — 按工具、项目和关键词筛选。已有会话保留原项目。点击「在此项目新建」会打开同项目的新会话。
- **原会话** — 先在 Mac 的 Codex 桌面端打开目标会话，再在网页选择它。看到「原会话」后首次发送会提示确认权限。消息可排队，桌面端接收前可尝试撤回。桌面端收到后，请在 Mac 上处理停止和审批。
- **新分支** — 从已有上下文创建新 ID。后续消息单独保存，网页只显示分支新增的消息。桌面端未持有会话时，网页可以用独立的只读 CLI 续聊。
- **图片** — 点击加号、粘贴或拖放，每次最多 4 张，每张原图不超过 25 MB。浏览器将图片转为 JPEG，长边最多 1568 像素。点击历史缩略图可放大。仅有外部路径的旧附件可能无法显示。
- **阅读与输入** — 显示最近 120 条消息。支持深色模式、Markdown 表格、代码复制、语音转录清理。桌面浏览器按 Enter 发送，Shift + Enter 换行。

### 状态与权限

「原会话」使用 Codex 实验性 `thread/queue/*` 接口，依据桌面写入锁、本地会话元数据和消息回执判断状态。开发时验证的 CLI 版本为 `0.180.0-alpha.5.1`。客户端升级后接口或日志格式可能变化。同步采用轮询，前台通常间隔 1–3 秒。

**原会话和 Antigravity 会沿用桌面权限**，可能操作文件、运行命令或调用插件。网页不会自动批准操作。遇到等待确认、长时间排队或接收状态不明，请先检查桌面端，避免重复发送。关闭网页或停止本服务不代表已取消桌面端接收的任务。

## 手机与远程访问

优先通过可信的私有网络或 SSH 隧道访问。以下命令在另一台有 SSH 客户端的设备上执行，将示例用户名和主机名换成自己的 Mac。Mac 需要已启用 SSH 且运行工作台。

```bash
ssh -N -L 8890:127.0.0.1:8890 user@mac-host
```

保持连接，在该设备浏览器打开 [工作台](http://127.0.0.1:8890/chat/)。

如需通过 FRP 访问，仓库提供可选的 [Caddy 配置](deploy/Caddyfile.example) 和 [frpc 配置](deploy/frpc.toml.example)。这些是部署模板，需按自己的域名、证书、代理和端口修改。

1. 在仓库外复制模板。准备自己的证书和密钥，将域名、证书路径、FRP 服务地址和令牌文件路径替换为自己的值。
2. 在 Caddy 进程环境中设置 `WEB_USER` 和 `WEB_PASSWORD_HASH`。用 `caddy hash-password` 交互生成密码哈希，保留原有的 Host 和 Origin 校验。
3. 先验证反向代理和登录，再开启 FRP。示例使用公网 TCP 443 → Mac 上的 HTTPS 8443 → 本机工作台 8890。若修改端口，记得一并调整外部 Origin 和内部 Host。
4. 先在未登录的浏览器中确认页面和会话接口均要求登录。不要将 FRP 令牌、密码、私钥、日志或历史数据库提交到 Git。

## 开发与测试

```bash
python3 -m unittest discover -s tests -v
```

测试使用模拟数据和临时本机端口，不调用付费模型。可另外运行 `node --check web/chat.js` 和 `node --check web/format.js`。

| 文件 | 职责 |
| --- | --- |
| `server.py` | 独立启动、静态文件白名单、响应头 |
| `bridge.py` | 会话列表、项目校验、作业状态、发送和停止 |
| `desktop_queue.py` | Codex 桌面队列、消息回执和撤回 |
| `codex_chat.py`、`providers.py` | 本地日志解析、项目关联、CLI 与网关适配 |
| `uploads.py` | 图片校验、临时文件、历史附件读取 |
| `web/` | 原生 HTML、CSS 和 JavaScript 界面 |

## 来源与许可

本项目从 [Mukicheung/SymHost](https://github.com/Mukicheung/SymHost/tree/69b86158b652306db6764e03c44f42481d314cdc) 的本机部署中独立整理，聚焦聊天工作台。总控台、用量看板、全文检索服务及 Antigravity 网关由上游项目提供。保留原项目的 [MIT 许可](LICENSE)。浏览器内置 [Marked 17.0.5](web/marked-LICENSE.md)。
