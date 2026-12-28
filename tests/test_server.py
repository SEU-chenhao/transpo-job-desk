import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from transpo_desk.server import serve


class TestServerAPI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.server = serve(host="127.0.0.1", port=0, data_dir=self.data_dir)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_full_api_workflow(self):
        # 1. Watchlist & Overview
        st, wl = self._req("/api/watchlist")
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(wl["categories"]), 4)

        # 2. Import notice & query jobs
        st, imp = self._req("/api/import", "POST", {
            "text": "单位：南京地铁\n岗位：轨道交通规划暑期实习生\n地点：南京\n截止：2027-03-15\n链接：https://www.njmetro.com.cn/"
        })
        self.assertEqual(st, 200)
        self.assertEqual(imp["count"], 1)

        st, jobs = self._req("/api/jobs?track=planning_soe&only_new=1")
        self.assertEqual(st, 200)
        self.assertEqual(jobs["total"], 1)

        # 3. Reject javascript: URL on application create
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req("/api/applications", "POST", {
                "company": "BadCo", "title": "Role", "url": "javascript:alert(1)"
            })
        self.assertEqual(ctx.exception.code, 400)

        # 4. Create application, advance stage, undo
        st, created = self._req("/api/applications", "POST", {
            "company": "南京地铁", "title": "轨道交通规划暑期实习生", "stage": "shortlisted", "deadline": "2027-03-15"
        })
        self.assertEqual(st, 201)
        app_id = created["app_id"]

        st, moved = self._req("/api/applications/event", "POST", {
            "app_id": app_id, "type": "stage_change", "to_stage": "applied"
        })
        self.assertEqual(moved["application"]["stage"], "applied")

        st, undone = self._req("/api/applications/event", "POST", {
            "app_id": app_id, "type": "undo"
        })
        self.assertEqual(undone["application"]["stage"], "shortlisted")

        # 5. Overview, Health, Digest
        st, ov = self._req("/api/overview")
        self.assertEqual(st, 200)
        self.assertEqual(ov["stats"]["total_jobs"], 1)
        self.assertEqual(ov["stats"]["total_apps"], 1)

        st, dig = self._req("/api/digest", "POST", {"only_new": True})
        self.assertEqual(st, 200)
        self.assertIn("南京地铁", dig["markdown"])


if __name__ == "__main__":
    unittest.main()
