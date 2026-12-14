import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("plan_validation", ROOT / "scripts/plan_validation.py")
pv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pv)

REG = {
    "radar_articles": [{"source_id": "RADAR_43167321"}, {"source_id": "RADAR_43161482"}],
    "pubmed_papers": [{"source_id": "PM_43161474"}],
    "news_items": [],
}


class PlanValidationTest(unittest.TestCase):
    def test_pm_radar_prefix_swap_is_repaired(self):
        # Regression: 2026-12-12 preview, S14 newsletter_cta.
        plan = {"titles": [], "thumbnail": {}, "scenes": [{
            "id": "S14", "component": "newsletter_cta",
            "source_ids": ["PM_43167321", "PM_43161482", "PM_43161474"],
            "data": {}, "lines": [],
        }]}
        self.assertEqual(len(pv.validate_plan(plan, REG)), 2)
        changes = pv.normalize_plan(plan, REG)
        self.assertEqual(len(changes), 2)
        self.assertEqual(plan["scenes"][0]["source_ids"],
                         ["RADAR_43167321", "RADAR_43161482", "PM_43161474"])
        self.assertEqual(pv.validate_plan(plan, REG), [])

    def test_truly_unknown_id_still_blocks(self):
        plan = {"titles": [], "thumbnail": {}, "scenes": [{
            "id": "S01", "component": "source_spotlight",
            "source_ids": ["PM_99999999"], "data": {}, "lines": [],
        }]}
        pv.normalize_plan(plan, REG)
        self.assertEqual(len(pv.validate_plan(plan, REG)), 1)

    def test_empty_spotlight_filled_from_data_source_id(self):
        plan = {"titles": [], "thumbnail": {}, "scenes": [{
            "id": "S03", "component": "source_spotlight", "source_ids": [],
            "data": {"source_id": "PM_43167321"}, "lines": [],
        }]}
        pv.normalize_plan(plan, REG)
        self.assertEqual(plan["scenes"][0]["source_ids"], ["RADAR_43167321"])
        self.assertEqual(pv.validate_plan(plan, REG), [])

    def test_brand_and_causal_still_block(self):
        plan = {"titles": ["Leqembi 新突破"], "thumbnail": {}, "scenes": [{
            "id": "S01", "component": "big_statement", "source_ids": [],
            "data": {}, "lines": [{"id": "L01", "text": "這證明導致失智"}],
        }]}
        issues = pv.validate_plan(plan, REG)
        self.assertTrue(any("BRAND_NAME_RISK" in i for i in issues))
        self.assertTrue(any("CAUSAL_OVERCLAIM" in i for i in issues))


if __name__ == "__main__":
    unittest.main()
