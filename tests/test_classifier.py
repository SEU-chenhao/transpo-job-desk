import unittest

from transpo_desk.core.classifier import classify_and_score, is_domain_relevant, load_profile
from transpo_desk.core.model import JobLead


class TestClassifier(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile()

    def test_noise_wealth_planner_rejected(self):
        lead = JobLead(
            key="ncss:wealth",
            source_id="ncss",
            source_label="NCSS",
            company="某证券公司",
            title="财富规划师",
            city="上海",
            org_property="国有企业",
        )
        _, kept = classify_and_score(lead, self.profile)
        self.assertFalse(kept)

    def test_planning_soe_summer_intern_high_score(self):
        lead = JobLead(
            key="ncss:jsti",
            source_id="ncss",
            source_label="NCSS",
            company="苏交科集团",
            title="交通规划工程师（暑期实习）",
            city="南京",
            org_property="国有企业",
            jd="负责综合交通规划、轨道交通客流分析与 GIS 建模。",
        )
        scored, kept = classify_and_score(lead, self.profile)
        self.assertTrue(kept)
        self.assertEqual(scored.track, "planning_soe")
        self.assertEqual(scored.kind, "summer_intern")
        self.assertGreaterEqual(scored.score, 75)

    def test_smart_mobility_daily_intern_and_relevance(self):
        lead = JobLead(
            key="moka:didiglobal",
            source_id="moka",
            source_label="Moka",
            company="滴滴",
            title="日常实习-自动驾驶仿真与交通流优化算法",
            city="上海",
            jd="基于 SUMO 与 Python 进行路径规划与交通流仿真。",
        )
        scored, kept = classify_and_score(lead, self.profile)
        self.assertTrue(kept)
        self.assertEqual(scored.track, "smart_mobility")
        self.assertEqual(scored.kind, "daily_intern")
        self.assertTrue(is_domain_relevant(scored, self.profile))

    def test_irrelevant_tencent_game_art_filtered(self):
        lead = JobLead(
            key="tencent:art",
            source_id="tencent",
            source_label="腾讯",
            company="腾讯",
            title="游戏美术实习生",
            city="深圳",
            kind="intern",
            jd="负责角色原画设计。",
        )
        self.assertFalse(is_domain_relevant(lead, self.profile))


if __name__ == "__main__":
    unittest.main()
