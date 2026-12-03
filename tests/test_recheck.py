from copy import deepcopy
import sqlite3
import unittest

from engine import analyze_case, get_case
import recheck


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.case_id = "RX-001"
        self.workspace = recheck.workspace(self.case_id)
        self.baseline = self.workspace["baseline"]["record_digest"]

    def test_mixed_changes_are_deterministic_and_preserve_original(self):
        original = deepcopy(get_case(self.case_id))
        result = recheck.compare(self.case_id, self.workspace["demo_edits"], self.baseline)
        reordered = dict(reversed(list(self.workspace["demo_edits"].items())))
        self.assertEqual(result, recheck.compare(self.case_id, reordered, self.baseline))
        self.assertEqual(result["counts"], {"introduced": 2, "disappeared": 2,
                                          "evidence_changed": 1, "persisting": 0})
        self.assertEqual(result["baseline"]["summary"]["total"], result["proposed"]["summary"]["total"])
        self.assertEqual(get_case(self.case_id), original)
        self.assertEqual(analyze_case(original)["record_digest"], result["baseline"]["record_digest"])
        self.assertNotEqual(result["baseline"]["record_digest"], result["proposed"]["record_digest"])

    def test_disappearing_mismatch_can_be_an_empty_field(self):
        result = recheck.compare(self.case_id, {"discharge.procedure_side": ""}, self.baseline)
        conflict = next(row for row in result["deltas"] if row["rule_id"] == "C-PRC_DSC_SIDE")
        self.assertEqual(conflict["status"], "disappeared")
        self.assertIsNone(conflict["after"])
        self.assertEqual(conflict["anchors"][0]["before"]["excerpt"], "右侧")
        self.assertTrue(conflict["anchors"][0]["after"]["missing"])
        self.assertEqual(conflict["anchors"][1]["after"]["excerpt"], "左侧")

    def test_reject_unsafe_or_stale_edits(self):
        for edits in ({}, {"meta.age": "3"}, {"admission.clinician": "a"}, {"case.synthetic": "false"},
                     {"admission.chief": []}, {"admission.chief": "\x00"}, {"admission.chief": "\ud800"},
                     {"admission.chief": "x" * (recheck.MAX_FIELD + 1)}, {"discharge.procedure_side": "右侧"}):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                recheck.compare(self.case_id, edits, self.baseline)
        with self.assertRaises(recheck.RecheckConflict):
            recheck.compare(self.case_id, {"admission.chief": "演示主诉"}, "a" * 64)

    def test_save_requires_matching_preview_and_deduplicates(self):
        result = recheck.compare(self.case_id, self.workspace["demo_edits"], self.baseline)
        with sqlite3.connect(":memory:") as conn:
            conn.row_factory = sqlite3.Row
            recheck.ensure_schema(conn)
            with self.assertRaises(recheck.RecheckConflict):
                recheck.save(conn, result, "b" * 64, "t1")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM recheck_comparisons").fetchone()[0], 0)
            packet = recheck.save(conn, result, recheck.digest(result), "t1")
            self.assertEqual(packet, recheck.save(conn, result, recheck.digest(result), "t2"))
            self.assertEqual(packet, recheck.load(conn, packet["key"]))
            conn.commit()
            self.assertEqual(recheck.history(conn, self.case_id, 8, 0)["total"], 1)
            conn.execute("UPDATE recheck_comparisons SET payload = ?", ("{}",))
            with self.assertRaises(recheck.RecheckConflict):
                recheck.load(conn, packet["key"])

    def test_archive_retains_historical_fields_and_order(self):
        with sqlite3.connect(":memory:") as conn:
            conn.row_factory = sqlite3.Row
            recheck.ensure_schema(conn)
            entries = []
            for side in ("待核对 A", "待核对 B"):
                delta = recheck.compare(self.case_id, {"discharge.procedure_side": side}, self.baseline)
                entries.append(recheck.save(conn, delta, recheck.digest(delta), side))
            conn.commit()
            self.assertEqual(recheck.load(conn, entries[0]["key"])["comparison"]["edits"][0]["after"], "待核对 A")
            self.assertEqual(recheck.history(conn, self.case_id, 1, 1)["comparisons"][0]["key"], entries[0]["key"])


if __name__ == "__main__":
    unittest.main()
