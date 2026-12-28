import unittest
from datetime import date

from transpo_desk.core.model import can_transition, fold_events, safe_http_url


class TestModelStateMachine(unittest.TestCase):
    def test_valid_and_invalid_transitions(self):
        self.assertTrue(can_transition("shortlisted", "applied"))
        self.assertTrue(can_transition("applied", "assessment"))
        self.assertTrue(can_transition("interview_1", "offer"))
        self.assertFalse(can_transition("shortlisted", "offer"))
        self.assertFalse(can_transition("offer", "applied"))

    def test_fold_undo_correct_ddl_and_silence(self):
        today = date(2026, 12, 28)
        events = [
            {
                "type": "created",
                "app_id": "a1",
                "company": "苏交科",
                "title": "交通规划实习生",
                "stage": "shortlisted",
                "deadline": "2026-12-30",
                "at": "2026-12-20T10:00:00",
            },
            {
                "type": "stage_change",
                "app_id": "a1",
                "to_stage": "applied",
                "at": "2026-12-20T11:00:00",
            },
            {
                "type": "stage_change",
                "app_id": "a1",
                "to_stage": "offer",  # 非法跳转应被忽略
                "at": "2026-12-21T09:00:00",
            },
        ]
        apps = fold_events(events, today=today, silence_days=7, ddl_warn_days=3)
        a1 = apps["a1"]
        self.assertEqual(a1["stage"], "applied")
        self.assertTrue(a1["is_silent"])
        self.assertEqual(a1["days_since_update"], 8)
        self.assertTrue(a1["can_undo"])

        # 撤销回到 shortlisted，DDL 预警生效（剩余 2 天）
        events.append({"type": "undo", "app_id": "a1", "at": "2026-12-28T09:00:00"})
        apps2 = fold_events(events, today=today, silence_days=7, ddl_warn_days=3)
        self.assertEqual(apps2["a1"]["stage"], "shortlisted")
        self.assertTrue(apps2["a1"]["is_ddl_urgent"])
        self.assertEqual(apps2["a1"]["days_until_deadline"], 2)

        # 手动更正到 interview_1
        events.append({"type": "correct", "app_id": "a1", "to_stage": "interview_1", "reason": "HR电话确认", "at": "2026-12-28T10:00:00"})
        apps3 = fold_events(events, today=today)
        self.assertEqual(apps3["a1"]["stage"], "interview_1")

    def test_safe_http_url(self):
        self.assertEqual(safe_http_url("https://example.com/job"), "https://example.com/job")
        self.assertEqual(safe_http_url("http://example.com"), "http://example.com")
        self.assertEqual(safe_http_url("javascript:alert(1)"), "")
        self.assertEqual(safe_http_url("data:text/html,hi"), "")


if __name__ == "__main__":
    unittest.main()
