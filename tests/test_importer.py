import json
import unittest

from transpo_desk.core.classifier import load_profile
from transpo_desk.core.importer import smart_import


class TestImporter(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile()

    def test_tsv_import(self):
        raw = "公司\t岗位\t城市\t截止\t链接\n华设设计集团\t交通规划实习生\t南京\t2027-03-10\thttps://www.cadg.com/\n"
        leads = smart_import(raw, self.profile)
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].company, "华设设计集团")
        self.assertEqual(leads[0].deadline, "2027-03-10")
        self.assertEqual(leads[0].track, "planning_soe")

    def test_json_import(self):
        raw = json.dumps([{"company": "顺丰", "title": "运筹优化算法暑期实习生", "city": "深圳", "url": "https://campus.sf-express.com/"}], ensure_ascii=False)
        leads = smart_import(raw, self.profile)
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].kind, "summer_intern")
        self.assertEqual(leads[0].track, "smart_mobility")

    def test_notice_text_import(self):
        raw = """【暑期实习】深圳市城市交通规划设计研究中心招聘智慧交通实习生
地点：深圳/南京
补贴：220-260元/天
截止时间：2027年3月20日
投递链接：https://www.sutpc.com/campus"""
        leads = smart_import(raw, self.profile)
        self.assertEqual(len(leads), 1)
        lead = leads[0]
        self.assertIn("城市交通规划设计研究中心", lead.company)
        self.assertEqual(lead.deadline, "2027-03-20")
        self.assertEqual(lead.url, "https://www.sutpc.com/campus")
        self.assertEqual(lead.kind, "summer_intern")


if __name__ == "__main__":
    unittest.main()
