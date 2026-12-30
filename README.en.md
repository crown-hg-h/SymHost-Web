# We Are Family · 伐木累

[简体中文](README.md) · **English**

> What matters most is living well together as a family.

**Bring Codex, Claude Code, and Antigravity into one project chat on your Mac.** Give the group a brief once. Codex can outline the piece, Claude Code can draft it, and Antigravity can flag what a reader might miss. Agents can mention each other and pick up the conversation without you copying messages between apps.

[Quick start](#quick-start) · [Working in a group](#working-in-a-group) · [Live follow-ups](#live-follow-ups-in-codex) · [Mobile access](#mobile-access) · [User guide in Chinese](docs/guide.md)

![Writing together in We Are Family. The planner sets the direction, the writer drafts a launch post, and the editor adds a privacy note.](docs/workbench.en.png)

## Quick start

You need macOS, Python 3.11 or later, and at least one installed client that you've signed in to. You can use Codex alone and give each group member a different role. The basic server uses the Python standard library. The frontend needs no build step.

```bash
git clone https://github.com/crown-hg-h/family-is-all-you-need.git
cd family-is-all-you-need
python3 server.py
```

Open [We Are Family](http://127.0.0.1:8890/chat/). To switch languages, open **设置** in the sidebar and select **English**. Click **New group**, choose a project folder, and name three members Planner, Writer, and Editor. Try this prompt.

> @Planner Write a launch post for Weekly Review. Focus on choosing what to share. Bring in the writer and editor.

Mention one member to let them reply first. Without a mention, everyone replies in order. Each member gets one turn per round. The default limit is one round, and you can raise it to ten. Enter sends a message. Shift + Enter adds a line break.

## Working in a group

- **Invite another agent.** In a one-on-one chat, click **Invite agent** to start a group with the last 20 or 120 text messages, or start fresh. The original chat stays intact. Future messages stay in their respective chats. You can add members to an existing group once the discussion ends. Groups support two to six agents.
- **Share the brief.** Put project conventions in **Group settings & context**. Each agent receives the brief, your latest request, and recent group messages while keeping its own native session where supported. Group chat works without an MCP server and currently accepts text. Choosing a folder does not automatically send its contents.
- **Review the work.** Choose each member’s role, model, available speed options, and approval mode. Expand **Activity** to see progress updates and command summaries. These stay out of the group context. Supported clients show approval requests above the message box.
- **Check remaining quota.** The sidebar gauge shows remaining percentages and reset times reported by each client. Members on one account share its quota. Claude Code only shows unexpired limits reported since the server started. If none are available, run `/usage` in Claude Code.

## Live follow-ups in Codex

To steer a running desktop task, the web app must connect to the same Codex server as the desktop app.

| Situation | What happens when you send |
| --- | --- |
| Codex is running in the web app or on a shared server | Your follow-up goes to the active turn. A running command may finish first. |
| A separate desktop process is busy | Your draft stays in the composer by default. You can allow queuing in **Settings**. |
| A separate desktop process holds a group member’s session | The group waits for release, then resumes the same session. The request has not been sent while it waits. |

The app never forks a session automatically. To set up a shared server, finish any active tasks first. With the Codex CLI on your PATH, start the server in one terminal.

```bash
codex app-server --listen "unix://$HOME/.codex/family-codex.sock"
```

In another terminal, run the following from the project folder in place of the basic server command.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install 'websockets>=15,<17'
FAMILY_CODEX_SOCKET="$HOME/.codex/family-codex.sock" .venv/bin/python server.py
```

Quit ChatGPT with Command + Q and reopen it with [ChatGPT-Family.command](deploy/ChatGPT-Family.command). The launcher sets the connection for that launch only. Desktop support depends on your installed version.

**Codex chats started or resumed by the web app use full access.** Codex can read and write files outside the project, run commands, and access the network without asking for approval. Desktop-managed chats retain desktop permissions. Group chats use each member’s settings.

## Mobile access

**Leave your Mac at home and pick up the conversation on your phone.** Keep your Mac awake, online, and running the server. Use [FRP](deploy/frpc.toml.example) to forward public port 443 to [Caddy](deploy/Caddyfile.example) on the Mac. Caddy handles HTTPS and authentication before forwarding requests to the local app. Open `https://your-domain.example/chat/` on your phone to chat, check progress, and respond to web approval requests.

Replace the domain, certificate paths, relay settings, and credentials in the templates. Verify that signed-out visitors cannot access either the chat or its API. Never forward port `8890` directly to the public internet. You can also use a private network or an SSH tunnel.

## Clients and local data

- **Codex** uses local session logs and the bundled or installed CLI. Use `CODEX_BIN` to set its path.
- **Claude Code** reads local project history and uses the signed-in `claude` CLI. You can set `CLAUDE_BIN`.
- **Antigravity** uses the local `agy` CLI for group members with a selected model or approval mode. Set `AGY_BIN` if needed. Desktop conversations require the separate SymHost gateway.
- **Images** in supported individual chats require `jpegtran`. On macOS, install it with `brew install jpeg-turbo`.

This single-user app listens on `127.0.0.1:8890` without a login screen. Keep it off the public internet. Chat history lives on your Mac, and model requests still send relevant content to the services you select. Mentions control who replies first. Other group members may read that message later.

Run the local tests with `python3 -m unittest discover -s tests -v`.

## Credits and license

Adapted from a local deployment of [Mukicheung/SymHost](https://github.com/Mukicheung/SymHost/tree/69b86158b652306db6764e03c44f42481d314cdc) under the [MIT License](LICENSE). Markdown rendering uses [Marked](web/marked-LICENSE.md).
