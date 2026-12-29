#!/bin/bash
set -eu
socket="$HOME/.codex/family-codex.sock"
if [[ ! -S "$socket" ]]; then
    echo "共享 Codex 服务尚未启动，请检查 local.family-codex。"
    exit 1
fi
if pgrep -x ChatGPT >/dev/null; then
    echo "请先在 ChatGPT 按 ⌘Q 完全退出，再打开这个启动器。"
    exit 1
fi
exec /usr/bin/open --env "CODEX_APP_SERVER_WS_URL=ws+unix://$socket:/rpc" -a /Applications/ChatGPT.app

