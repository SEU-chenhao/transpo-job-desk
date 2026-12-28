from datetime import date
import os
import unittest
from unittest.mock import patch

from transpo_desk.core.digest import build_daily_digest
from transpo_desk.notify.push import push_all


class TestDigestAndPush(unittest.TestCase):
    def test_digest_groups_tracks_and_reminders(self):
        leads = [
            {
                "key": "k1", "company": "苏交科", "title": "交通规划暑期实习",
                "city": "南京", "kind": "summer_intern", "track": "planning_soe",
                "score": 88, "url": "https://www.jsti.com/", "deadline": "2026-12-30",
            },
            {
                "key": "k2", "company": "滴滴", "title": "交通仿真日常实习",
                "city": "上海", "kind": "daily_intern", "track": "smart_mobility",
                "score": 84, "url": "https://app.mokahr.com/campus_apply/didiglobal",
            },
            {
                "key": "k3", "company": "南京地铁", "title": "线网规划（2027秋招）",
                "city": "南京", "kind": "campus_autumn", "track": "planning_soe",
                "score": 76, "url": "https://www.njmetro.com.cn/",
            },
        ]
        apps = {
            "a1": {
                "company": "深城交", "title": "咨询实习", "deadline": "2026-12-29",
                "days_until_deadline": 1, "is_ddl_urgent": True, "is_ddl_overdue": False,
                "is_silent": False,
            },
            "a2": {
                "company": "美团", "title": "运筹实习", "stage_label": "已投递",
                "days_since_update": 9, "is_ddl_urgent": False, "is_ddl_overdue": False,
                "is_silent": True,
            },
        }
        health = [{"id": "ncss", "label": "NCSS", "ok": False, "count": 0, "consecutive_failures": 2, "error": "timeout"}]
        title, md = build_daily_digest(leads, new_keys={"k1", "k2", "k3"}, apps=apps, health_summary=health, today=date(2026, 12, 28))
        self.assertIn("新增 3 / 实习 2", title)
        self.assertIn("苏交科", md)
        self.assertIn("滴滴", md)
        self.assertIn("南京地铁", md)
        self.assertIn("DDL 剩余 1 天", md)
        self.assertIn("沉默 9 天", md)
        self.assertIn("连续失败 2 次", md)

    def test_push_all_no_secret_leak(self):
        fake_calls = []

        def fake_poster(url, payload):
            fake_calls.append((url, payload))
            return 200, "ok"

        with patch.dict(os.environ, {
            "SERVERCHAN_SENDKEY": "SECRET_KEY_12345",
            "FEISHU_WEBHOOK": "https://open.feishu.cn/open-apis/bot/v2/hook/SECRET_HOOK",
        }, clear=True):
            res = push_all("标题", "正文", poster=fake_poster)
            self.assertEqual(len(res), 2)
            self.assertTrue(all(r["ok"] for r in res))
            serialized = str(res)
            self.assertNotIn("SECRET_KEY_12345", serialized)
            self.assertNotIn("SECRET_HOOK", serialized)
            self.assertEqual(len(fake_calls), 2)


if __name__ == "__main__":
    unittest.main()
