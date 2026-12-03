from copy import deepcopy
import sqlite3
import unittest

import applicability as reach
from engine import CASES, analyze_case, record_digest
import recheck


class ApplicabilityTests(unittest.TestCase):
    def state(self, row, rule_id):
        return reach.classify(row, reach.RULE_BY_ID[rule_id])

    def test_all_golden_trigger_ids_unchanged_and_denominators_partition(self):
        cases = reach.cohort()
        rules = reach.rule_scope()
        report = reach.matrix(cases, rules, {})
        self.assertEqual(report["summary"]["effective"]["total"], 3136)
        self.assertEqual(report["summary"]["effective"]["evaluable"], 3047)
        self.assertEqual(report["summary"]["effective"]["eligible"], 3083)
        self.assertEqual(sum(report["summary"]["effective"][key] for key in reach.STATES), 3136)
        for case, row in zip(cases, report["cells"]):
            matrix_ids = {rule["id"] for index, rule in enumerate(rules) if row["before"][index] == "T"}
            self.assertEqual(matrix_ids, {item["rule_id"] for item in analyze_case(case)["findings"]})
        self.assertIsNone(reach.metrics(reach.Counter(unassessable=1))["trigger_rate"])
        self.assertIsNone(reach.metrics(reach.Counter(not_applicable=1))["coverage"])

    def test_optional_absence_explicit_negative_is_not_unknown(self):
        self.assertEqual(self.state(CASES["RX-011"],"C-PRC-RECORD")[:2], ("not_applicable","operation_not_declared"))
        self.assertEqual(self.state(CASES["RX-011"],"F-PRC-COMPLICATION")[:2],
                         ("not_applicable","procedure_explicitly_absent"))
        self.assertEqual(self.state(CASES["RX-025"],"C-PRC-RECORD")[0], "triggered")
        self.assertEqual(self.state(CASES["RX-025"],"F-PRC-COMPLICATION")[:2],
                         ("unassessable","document_unavailable"))
        unknown = deepcopy(CASES["RX-011"])
        unknown["docs"]["discharge"]["operation_performed"] = ""
        self.assertEqual(self.state(unknown,"C-PRC-RECORD")[:2], ("unassessable","operation_unknown"))

    def test_lab_guard_distinguishes_mismatch_missing_and_invalid(self):
        base = deepcopy(CASES["RX-003"])
        self.assertEqual(self.state(base,"C-LAB-RESULT_VALUE")[0], "triggered")
        base["docs"]["course"]["test"] = "另一个模拟项目"
        base["docs"]["course"]["result_value"] = ""
        self.assertEqual(self.state(base,"C-LAB-RESULT_VALUE")[:2], ("not_applicable","guard_mismatch"))
        base["docs"]["course"]["test"] = ""
        self.assertEqual(self.state(base,"C-LAB-RESULT_VALUE")[:2], ("unassessable","guard_missing"))
        base["docs"]["course"]["test"] = base["docs"]["lab"]["test"] = 3
        self.assertEqual(self.state(base,"C-LAB-RESULT_VALUE")[:2], ("unassessable","invalid_operand"))

    def test_format_finding_and_unknown_comparison_have_local_evidence(self):
        case = deepcopy(CASES["RX-005"])
        case["docs"]["course"]["created_at"] = "不是日期"
        case["docs"]["admission"]["age"] = "未录年龄"
        self.assertEqual(self.state(case,"F-CRS-CREATED_AT_FORMAT")[0], "triggered")
        result = reach.details(case,reach.RULE_BY_ID["F-CRS-DEADLINE"])
        self.assertEqual((result["state"],result["reason"]), ("unassessable","invalid_datetime"))
        self.assertEqual([anchor["path"] for anchor in result["fields"] if anchor["blocking"]], ["course.created_at"])
        self.assertEqual(self.state(case,"C-AGE")[:2], ("unassessable","invalid_operand"))

    def test_demo_deltas_and_csv_share_final_state_filter(self):
        cases = reach.cohort()
        rules = reach.rule_scope()
        report = reach.matrix(cases,rules,reach.overlays_for(cases,True,[],None))
        self.assertEqual(report["summary"]["paired_cases"],3)
        self.assertEqual(report["summary"]["changed"],9)
        rows = list(reach.csv_matrix(report,"not_applicable",True))
        self.assertEqual(len(rows),3)
        self.assertTrue(all(row[5] == "不适用" for row in rows[1:]))
        self.assertIn("已触发",{row[4] for row in rows[1:]})
        self.assertIn("未发现异常",{row[4] for row in rows[1:]})

    def test_live_archive_uses_same_baseline_and_revised_version(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        recheck.ensure_schema(conn)
        case = CASES["RX-001"]
        contrast = recheck.compare(case["id"],{"admission.chief":"演练主诉"},record_digest(case))
        original = recheck.save(conn,contrast,recheck.digest(contrast),"now")
        overlay = reach.overlays_for([case],False,[original["key"]],conn)[case["id"]]
        self.assertEqual(overlay[1]["archive_digest"],original["payload_digest"])
        self.assertEqual(record_digest(overlay[0]),contrast["proposed"]["record_digest"])
        with self.assertRaises(ValueError):
            reach.overlays_for([CASES["RX-002"]],False,[original["key"]],conn)
        stale = deepcopy(case)
        stale["docs"]["admission"]["chief"] = "底稿另有更新"
        with self.assertRaises(recheck.RecheckConflict):
            reach.replay_source(stale, original)


if __name__ == "__main__":
    unittest.main()
