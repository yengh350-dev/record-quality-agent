from collections import Counter
from copy import deepcopy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine import evaluate
import release_gate as gate
from recheck import RecheckConflict, digest


class ReleaseGateTests(unittest.TestCase):
    def test_baseline_matches_frozen_oracle_and_unchanged_legacy_engine(self):
        config = gate.PRESETS["baseline"]["config"]
        report = gate.compare(config)
        self.assertEqual(sum(row["cases"] for row in report["suites"]), 44)
        self.assertEqual(sum(row["labels"] for row in report["suites"]), 3154)
        self.assertEqual(report["metrics"]["candidate"]["all"]["tp"], 62)
        self.assertEqual(report["verdict"], "passed")
        self.assertEqual(report["base_pack_digest"], report["candidate_pack_digest"])
        self.assertEqual(report["witnesses"]["cases"], [])
        self.assertEqual(evaluate()["match_count"], 54)
        self.assertIsNone(gate.counts_for(Counter())["recall"])
        self.assertIsNone(gate.counts_for(Counter())["false_discovery"])

    def test_pressure_counts_and_exact_reproduction(self):
        before = deepcopy(gate.RULES_BY_ID)
        report = gate.compare(gate.PRESETS["pressure"]["config"])
        self.assertEqual(gate.RULES_BY_ID, before)
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual((report["gate"]["false_negative"],report["gate"]["false_positive"],
                          report["gate"]["high_false_negative"]), (6,7,3))
        witness = report["witnesses"]
        self.assertTrue(witness["exact"])
        self.assertEqual(len(witness["obligations"]),10)
        self.assertEqual(len(witness["cases"]),5)
        risk = next(row for row in report["changes"] if row["case_id"]=="B-06" and row["rule_id"]=="C-LAB-RESULT_VALUE")
        self.assertEqual((risk["expected"],risk["after"]["state"],risk["issue"]), ("not_applicable","triggered","false_positive"))
        self.assertTrue(any(anchor["role"] == "guard" for anchor in risk["before"]["fields"]))
        self.assertFalse(any(anchor["role"] == "guard" for anchor in risk["after"]["fields"]))

    def test_exact_cover_greedy_fallback_and_stable_ties(self):
        support = {"A":{"1","2","3","4"}, "B":{"1","2","5"}, "C":{"3","4","6"},
                   "D":{"5"}, "E":{"6"}, "F":{"1","2","5"}}
        exact = gate.witness_set(support)
        self.assertEqual([row["id"] for row in exact["cases"]], ["B","C"])
        self.assertEqual(exact,gate.witness_set(dict(reversed(list(support.items())))))
        fallback = gate.witness_set(support,work_limit=0)
        self.assertFalse(fallback["exact"])
        self.assertEqual(len(fallback["cases"]),3)
        self.assertEqual(set().union(*(set(row["obligations"]) for row in fallback["cases"])),set(exact["obligations"]))

    def test_missing_or_corrupted_oracle_blocks_trial(self):
        with TemporaryDirectory() as sandbox:
            path = Path(sandbox)/"data"
            path.mkdir()
            (path/"cases.json").write_text("[]",encoding="utf-8")
            with patch.object(gate,"ROOT",Path(sandbox)), self.assertRaises(RecheckConflict):
                gate.compare(gate.PRESETS["baseline"]["config"])

    def test_freeze_requires_current_digest_deduplicates_and_replays(self):
        report = gate.compare(gate.PRESETS["pressure"]["config"])
        with sqlite3.connect(":memory:") as conn:
            conn.row_factory = sqlite3.Row
            gate.ensure_schema(conn)
            with self.assertRaises(RecheckConflict):
                gate.save(conn,report,"unrelated","a")
            self.assertEqual(gate.rows(conn),[])
            frozen = gate.save(conn,report,digest(report),"a")
            self.assertEqual(frozen,gate.save(conn,report,digest(report),"b"))
            self.assertEqual(frozen,gate.load(conn,frozen["key"]))
            self.assertTrue(gate.replay(frozen)["matches"])
            conn.execute("UPDATE release_gate_reports SET report_json = ?",("{}",))
            with self.assertRaises(RecheckConflict):
                gate.load(conn,frozen["key"])

    def test_enforced_parameter_envelope(self):
        valid = gate.PRESETS["baseline"]["config"]
        for overrides in ({"course_hours": True},{"course_hours": 0},{"admission_hours": 99},
                          {"trace_check":"false"},{"other_rule":True}):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                gate.compare({**valid,**overrides})


if __name__ == "__main__":
    unittest.main()
