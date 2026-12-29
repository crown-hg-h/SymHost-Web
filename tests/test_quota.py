import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import providers
import quota


class QuotaTests(unittest.TestCase):
    def test_codex_windows(self):
        data = dict(
            rateLimitsByLimitId={
                "codex": {
                    "primary": dict(
                        usedPercent=38, windowDurationMins=10080, resetsAt=12345
                    ),
                    "secondary": dict(
                        usedPercent=100, windowDurationMins=300, resetsAt=123
                    ),
                }
            }
        )
        with patch.object(quota.desktop_queue, "rpc", return_value=data) as rpc:
            rows = quota.read("codex", ("codex", {}, "/"))["rows"]
            self.assertEqual(rpc.call_args.args[-2], "account/rateLimits/read")
            self.assertEqual(rows[0], dict(label="每周", remaining=62, reset=12345))
            self.assertEqual(rows[1]["remaining"], 0)

    def test_agy_buckets(self):
        data = {
            "command": {
                "data": {
                    "groups": [
                        dict(
                            name="Gemini",
                            buckets=[
                                dict(
                                    name="Weekly",
                                    window="weekly",
                                    remaining_fraction=0.317,
                                    reset_time="2027-01-01T00:00:00Z",
                                ),
                                dict(
                                    name="Five hours",
                                    window="5h",
                                    remaining_fraction=0,
                                    reset_time=None,
                                ),
                            ],
                        )
                    ]
                }
            }
        }
        with patch("subprocess.check_output", return_value=json.dumps(data)):
            rows = quota.read("agy", None)["rows"]
            self.assertEqual(
                rows[0], dict(label="Gemini · 每周", remaining=31.7, reset=1798761600)
            )
            self.assertEqual(rows[1]["remaining"], 0)
        with patch("subprocess.check_output", side_effect=OSError):
            self.assertIn("note", quota.read("agy", None))

    def test_claude_limits_expire(self):
        with (
            patch.dict(quota.claude_limits, clear=True),
            patch("shutil.which", return_value="claude"),
        ):
            quota.record_claude(
                dict(
                    rateLimitType="five_hour",
                    utilization=0.65,
                    resetsAt=time.time() + 600,
                )
            )
            quota.record_claude(
                dict(
                    rateLimitType="seven_day", utilization=0.9, resetsAt=time.time() - 1
                )
            )
            rows = quota.read("claude", None)["rows"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["remaining"], 35)

    def test_local_models(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(providers, "HOME", Path(tmp)),
        ):
            path = Path(tmp) / ".codex/models_cache.json"
            path.parent.mkdir()
            path.write_text(
                json.dumps(
                    {
                        "models": [
                            dict(
                                slug="abc",
                                display_name="Demo",
                                visibility="list",
                                additional_speed_tiers=["fast"],
                                supported_reasoning_levels=[dict(effort="high")],
                            ),
                            dict(slug="hidden", visibility="hide"),
                        ]
                    }
                )
            )
            self.assertEqual(
                providers.model_choices("codex"),
                {
                    "abc": dict(
                        name="Demo", fast=True, efforts=["high"], defaultEffort=None
                    )
                },
            )
        with patch("subprocess.check_output", return_value="neon-high\tNeon (High)\n"):
            self.assertEqual(
                providers.model_choices("agy"), {"neon-high": dict(name="Neon (High)")}
            )
