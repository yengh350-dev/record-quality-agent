from copy import deepcopy
import unittest

from engine import CASES, value_at
import planner
import recheck
from training_cases import training_case


class PlannerTests(unittest.TestCase):
    def test_shared_evidence_joint_search_beats_greedy(self):
        case = training_case("RX-901")
        result = planner.optimize(case, budget=2)
        self.assertNotIn(case["id"], CASES)
        self.assertEqual(result["baseline"]["summary"]["high"], 2)
        self.assertEqual(result["greedy"]["summary"]["high"], 1)
        self.assertEqual(result["joint"]["summary"]["high"], 0)
        self.assertTrue(result["joint"]["strict_gain"])
        self.assertEqual(len(result["plans"][0]["edits"]), 2)
        self.assertTrue(all(edit["sources"][0]["path"] == "admission.allergy"
                            for edit in result["plans"][0]["edits"]))

    def test_dense_pool_complete_and_candidate_replay_matches_recheck(self):
        case = training_case("RX-900")
        before = deepcopy(case)
        result = planner.optimize(case, budget=4)
        self.assertEqual(case, before)
        self.assertTrue(result["search"]["complete"])
        self.assertEqual(result["search"]["candidates"], 12)
        self.assertEqual(result["search"]["considered"], 793)
        self.assertEqual(result["search"]["replayed"] + result["search"]["incompatible"], 793)
        self.assertEqual(result["joint"]["summary"]["high"], 3)
        for plan in result["plans"]:
            edits = {edit["target"]["path"]: edit["after"] for edit in plan["edits"]}
            for edit in plan["edits"]:
                self.assertEqual(value_at(case, edit["sources"][0]["path"]), edit["after"])
                self.assertNotIn(edit["sources"][0]["path"], edits)
            contrast = recheck.compare(case["id"], edits, result["baseline"]["record_digest"])
            self.assertEqual(contrast["proposed"]["record_digest"], plan["record_digest"])
            self.assertEqual(contrast["proposed"]["summary"], plan["summary"])
            for key in ("introduced", "disappeared", "evidence_changed"):
                self.assertEqual(sorted(row["rule_id"] for row in contrast["deltas"] if row["status"] == key),
                                 plan["impact"][key])

    def test_locked_field_is_available_only_as_source_and_budget_limits(self):
        case = training_case("RX-901")
        plan = planner.optimize(case, 2, ("course.allergy",))
        for alternative in plan["plans"]:
            self.assertLessEqual(len(alternative["edits"]), 2)
            self.assertNotIn("course.allergy", {edit["target"]["path"] for edit in alternative["edits"]})
        self.assertEqual(plan["joint"]["summary"]["high"], 1)
        self.assertEqual(planner.optimize(case, 1)["joint"]["summary"]["high"], 1)
        with self.assertRaises(ValueError):
            planner.optimize(case, True)
        with self.assertRaises(ValueError):
            planner.optimize(case, 2, ("meta.admit_at",))

    def test_dormant_lab_fields_only_have_guard_links_when_supported(self):
        case = training_case("RX-900")
        result = planner.optimize(case, budget=1)
        key = "C-LAB-RESULT_VALUE"
        guards = [edge["field"] for edge in result["graph"]["edges"] if edge["rule"] == key and edge["role"] == "guard"]
        self.assertEqual(guards, ["course.test", "lab.test"])
        case["docs"]["course"]["test"] = "另一个模拟检验项"
        result = planner.optimize(case, budget=1)
        self.assertNotIn(key, {row["id"] for row in result["graph"]["rules"]})
        self.assertTrue(all(edit["target"]["path"] != "course.result_value" for row in result["plans"] for edit in row["edits"]))

    def test_saved_origin_rechecks_bounds_sources_and_values(self):
        case_id = "RX-901"
        analysis = planner.case_plan(case_id, 2, ())
        plan = analysis["plans"][0]
        edits = {edit["target"]["path"]: edit["after"] for edit in plan["edits"]}
        reference = {"key": plan["plan_key"], "budget": 2, "locked": []}
        provenance = planner.verified_origin(case_id, reference, edits, plan["record_digest"])
        self.assertEqual(provenance["key"], plan["plan_key"])
        self.assertEqual(len(provenance["sources"]), 2)
        with self.assertRaises(ValueError):
            planner.verified_origin(case_id, reference, {**edits, "course.allergy": "伪造"}, plan["record_digest"])
        with self.assertRaises(ValueError):
            planner.verified_origin(case_id, {**reference, "budget": 1}, edits, plan["record_digest"])


if __name__ == "__main__":
    unittest.main()
