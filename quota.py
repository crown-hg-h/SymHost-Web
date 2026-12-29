"""Read client-reported quotas without submitting a chat turn."""

import json
import shutil
import subprocess
import time

import desktop_queue
import providers


def bucket(label, percent, reset):
    return dict(label=label, remaining=round(max(0, min(100, percent)), 1), reset=reset)


def codex(settings):
    result = desktop_queue.rpc(*settings, "account/rateLimits/read", None)
    limits = result.get("rateLimitsByLimitId") or {"codex": result.get("rateLimits")}
    rows = []
    for key, limit in limits.items():
        if not limit:
            continue
        name = limit.get("limitName") or (key if key != "codex" else "")
        for period in ("primary", "secondary"):
            window = limit.get(period)
            if not window or window.get("usedPercent") is None:
                continue
            mins = window.get("windowDurationMins")
            label = {300: "5 小时", 10080: "每周"}.get(
                mins, f"{mins} 分钟" if mins else "使用额度"
            )
            rows.append(
                bucket(
                    f"{name} {label}".strip(),
                    100 - window["usedPercent"],
                    window.get("resetsAt"),
                )
            )
    return rows


def antigravity():
    output = subprocess.check_output(
        [providers.agy_bin(), "usage", "--json"],
        text=True,
        timeout=15,
        stderr=subprocess.DEVNULL,
    )
    rows = []
    for group in json.loads(output)["command"]["data"]["groups"]:
        for item in group["buckets"]:
            left = item.get("remaining_fraction")
            if left is None:
                continue
            period = {"weekly": "每周", "5h": "5 小时"}.get(
                item.get("window"), item["name"]
            )
            reset = providers.date(item.get("reset_time"))
            rows.append(
                bucket(
                    f"{group['name']} · {period}",
                    left * 100,
                    int(reset.timestamp()) if reset else None,
                )
            )
    return rows


# Claude reports limits during a turn. Don't run an extra prompt to query them.
claude_limits = {}


def record_claude(info):
    used, reset = info.get("utilization"), info.get("resetsAt")
    if not isinstance(used, (int, float)) or not isinstance(reset, (int, float)):
        return
    key = info.get("rateLimitType") or "使用额度"
    label = {"five_hour": "5 小时", "seven_day": "每周"}.get(key, key)
    claude_limits[key] = dict(
        bucket(label, (1 - used) * 100, reset), observed=int(time.time())
    )


def read(provider, settings):
    try:
        if provider == "codex":
            rows = codex(settings)
        elif provider == "agy":
            rows = antigravity()
        else:
            if not shutil.which(providers.claude_command(None)[0]):
                return {"note": "未找到 Claude Code CLI。"}
            rows = [
                r for r in claude_limits.copy().values() if r["reset"] > time.time()
            ]
            if not rows:
                return {"note": "暂无额度数据。可在 Claude Code 中输入 /usage 查看。"}
    except FileNotFoundError:
        return {"note": "未找到本机客户端。"}
    except (
        OSError,
        subprocess.SubprocessError,
        desktop_queue.QueueRejected,
        ValueError,
        KeyError,
        TypeError,
    ):
        return {"note": "查询失败，请检查客户端登录状态和网络。"}
    return {"rows": rows} if rows else {"note": "客户端未返回剩余额度。"}
