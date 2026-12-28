import json
from pathlib import Path
import tempfile
import unittest

from transpo_desk.core.site_builder import build_static_site
from transpo_desk.store.events import append_event
from transpo_desk.store.health import append_health
from transpo_desk.store.leads import write_auto_leads
from transpo_desk.store.lifecycle import update_lifecycle


class TestSiteBuilder(unittest.TestCase):
    def test_build_static_site_excludes_private_events_and_unsafe_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data_dir = base / "data"
            out_dir = base / "_site"

            leads = [
                {
                    "key": "ncss:1",
                    "source_id": "ncss",
                    "source_label": "NCSS",
                    "company": "苏交科集团",
                    "title": "交通规划暑期实习生",
                    "city": "南京",
                    "url": "https://www.jsti.com/",
                    "kind": "summer_intern",
                    "track": "planning_soe",
                    "score": 92,
                    "matched_tags": ["交通规划", "暑期实习"],
                },
                {
                    "key": "manual:bad",
                    "source_id": "manual",
                    "source_label": "manual",
                    "company": "BadCo",
                    "title": "测试",
                    "city": "上海",
                    "url": "javascript:alert(1)",
                    "kind": "intern",
                    "track": "smart_mobility",
                    "score": 40,
                },
            ]
            write_auto_leads(data_dir, leads, updated_at="2026-12-28T09:00:00")
            update_lifecycle(data_dir, leads, now_iso="2026-12-28T09:00:00", succeeded_source_ids={"ncss"})
            append_health(data_dir, [{"id": "ncss", "label": "NCSS", "ok": True, "count": 1, "ms": 200}], at_iso="2026-12-28T09:00:00")

            # 写入一条绝不能出现在静态站点 data.json 中的个人私密投递备注
            append_event(
                data_dir,
                {
                    "type": "created",
                    "app_id": "priv-1",
                    "company": "SECRET_COMPANY",
                    "title": "SECRET_ROLE",
                    "note": "SECRET_PERSONAL_NOTE_XYZ",
                },
            )

            res = build_static_site(data_dir, out_dir, site_url="https://seu-chenhao.github.io/transpo-job-desk/")
            self.assertEqual(res["stats"]["total_jobs"], 2)
            self.assertEqual(res["stats"]["intern_jobs"], 2)

            for fname in (".nojekyll", "data.json", "index.html", "styles.css", "app.js"):
                self.assertTrue((out_dir / fname).is_file(), f"missing {fname}")

            raw_json = (out_dir / "data.json").read_text(encoding="utf-8")
            self.assertNotIn("SECRET_COMPANY", raw_json)
            self.assertNotIn("SECRET_PERSONAL_NOTE_XYZ", raw_json)

            data = json.loads(raw_json)
            bad = next(j for j in data["jobs"] if j["key"] == "manual:bad")
            self.assertEqual(bad["url"], "")
            good = next(j for j in data["jobs"] if j["key"] == "ncss:1")
            self.assertEqual(good["url"], "https://www.jsti.com/")
            self.assertGreaterEqual(len(data["watchlist"]), 4)


if __name__ == "__main__":
    unittest.main()
