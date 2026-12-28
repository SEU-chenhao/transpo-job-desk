from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from transpo_desk.sources import beisen, meituan, moka, ncss, tencent
from transpo_desk.store.health import append_health, summarize_health
from transpo_desk.store.lifecycle import update_lifecycle

FIXTURES = Path(__file__).parent / "fixtures"


class TestSourceParsersAndStores(unittest.TestCase):
    def _load(self, name: str):
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    def test_ncss_fixture(self):
        leads = ncss.parse_list(self._load("ncss.json"))
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0].org_property, "国有企业")
        self.assertEqual(leads[0].salary, "4-6K/月")
        self.assertIn("job.ncss.cn/student/jobs/ncss-001/detail.html", leads[0].url)

    def test_moka_fixture_filters_stale(self):
        now = datetime(2026, 12, 28, tzinfo=timezone.utc)
        leads = moka.parse_list(
            self._load("moka.json"),
            {"orgId": "didiglobal", "label": "滴滴", "homeUrl": "https://app.mokahr.com/campus_apply/didiglobal"},
            now=now,
            max_age_days=180,
        )
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].company, "滴滴")
        self.assertNotIn("<p>", leads[0].jd)

    def test_meituan_fixture_intern_only(self):
        leads = meituan.parse_list(self._load("meituan.json"), intern_only=True)
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].title, "即时配送路径规划实习生")

    def test_tencent_fixture(self):
        leads = tencent.parse_list(self._load("tencent.json"))
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0].city, "深圳")

    def test_beisen_fixture_clears_placeholder_dates(self):
        leads = beisen.parse_list(
            self._load("beisen.json"),
            {"subdomain": "demo", "label": "某设计院", "homeUrl": "https://demo.zhiye.com/campus"},
        )
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].posted_at, "")
        self.assertEqual(leads[0].deadline, "")

    def test_lifecycle_new_gone_reposted(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            lead_a = {"key": "ncss:1", "source_id": "ncss", "company": "A", "title": "交通规划", "city": "南京"}
            lead_b = {"key": "ncss:2", "source_id": "ncss", "company": "B", "title": "物流优化", "city": "上海"}

            r1 = update_lifecycle(d, [lead_a, lead_b], now_iso="2026-12-26T08:00:00", succeeded_source_ids={"ncss"})
            self.assertEqual(set(r1["new_keys"]), {"ncss:1", "ncss:2"})

            # lead_b 消失 -> 标记 gone
            r2 = update_lifecycle(d, [lead_a], now_iso="2026-12-27T08:00:00", succeeded_source_ids={"ncss"})
            self.assertEqual(r2["gone_keys"], ["ncss:2"])

            # lead_b 重新出现 -> 标记 reposted
            r3 = update_lifecycle(d, [lead_a, lead_b], now_iso="2026-12-28T08:00:00", succeeded_source_ids={"ncss"})
            self.assertEqual(r3["reposted_keys"], ["ncss:2"])

    def test_health_consecutive_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            append_health(d, [{"id": "ncss", "label": "NCSS", "ok": True, "count": 10, "ms": 200}], at_iso="2026-12-26T08:00:00")
            append_health(d, [{"id": "ncss", "label": "NCSS", "ok": False, "count": 0, "error": "timeout", "ms": 12000}], at_iso="2026-12-27T08:00:00")
            append_health(d, [{"id": "ncss", "label": "NCSS", "ok": False, "count": 0, "error": "502", "ms": 900}], at_iso="2026-12-28T08:00:00")
            summary = summarize_health(d)
            self.assertEqual(summary[0]["consecutive_failures"], 2)
            self.assertEqual(summary[0]["last_ok_at"], "2026-12-26T08:00:00")


if __name__ == "__main__":
    unittest.main()
