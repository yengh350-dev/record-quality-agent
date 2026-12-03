from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
import intake
import intake_compare as compare


class IntakeCompareTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        variable = patch.object(app, "DATABASE", Path(directory.name) / "db.sqlite3")
        variable.start()
        self.addCleanup(variable.stop)
        app.init_db()

    def save(self, bundle, timestamp="time"):
        data = {"synthetic_only":True, "bundle_json":intake.canonical(bundle)}
        response = intake.preview(data)
        with app.database() as conn:
            archive, _ = intake.save(conn, {**data, "report_digest":response["report_digest"]}, timestamp)
        return archive

    def test_transition_truth_table_exhaustive(self):
        unchanged = [
            ["unchanged", "cleared", "masked", "rescoped"],
            ["new_trigger", "unchanged", "coverage_lost", "state_changed"],
            ["newly_visible", "state_changed", "unchanged", "state_changed"],
            ["newly_visible", "state_changed", "coverage_lost", "unchanged"],
        ]
        for (i, j), changes in product(product(range(4), repeat=2), (False, True)):
            with self.subTest(first=i, second=j, changed=changes):
                outcome = unchanged[i][j]
                if changes and i == j:
                    outcome = "persistent_evidence" if i == 0 else "evidence_changed"
                self.assertEqual(compare.classify(compare.STATES[i], compare.STATES[j], changes), outcome)

    def test_fixture_pair_uses_stable_population_and_paired_denominator(self):
        first = self.save(intake.example())
        second = self.save(intake.example(True))
        report = compare.compare(first, second)
        self.assertEqual(report["cohort"], {"paired":["SYN-A001","SYN-A002","SYN-A003"], "added":["SYN-A005"],
                                            "removed":["SYN-A004"],"total_cells":294})
        self.assertEqual([report["counts"][kind] for kind in ("cleared","masked","rescoped","new_trigger",
                                                               "persistent_evidence","state_changed","unchanged")],
                         [1,1,1,2,1,1,287])
        self.assertEqual(report["both_evaluable"]["denominator"], 257)
        self.assertEqual(report["both_evaluable"]["before_triggered"], 7)
        self.assertEqual(report["both_evaluable"]["after_triggered"], 8)
        self.assertEqual(sum(report["counts"].values()), 294)
        counted = Counter((row["before"],row["after"]) for row in report["rows"])
        counted.update((state,state) for _, _, state in report["unchanged"])
        for a,b in product(compare.STATES,repeat=2):
            self.assertEqual(counted[a,b], report["matrix"][a][b])
        self.assertEqual([{**x} for x in report["blockers"]],
                         [{"path":"admission.age", "cells":1, "high":0, "cases":["SYN-A001"]}])
        reverse = compare.compare(second, first)
        self.assertNotEqual(reverse["digest"], report["digest"])
        self.assertEqual(reverse["cohort"]["added"], report["cohort"]["removed"])
        self.assertEqual(reverse["matrix"]["unassessable"]["triggered"], report["matrix"]["triggered"]["unassessable"])
        self.assertEqual(report, compare.compare(first, second))

    def test_exact_value_hash_detects_hidden_suffix_and_document_presence(self):
        first = intake.example()
        first["cases"][0]["docs"]["admission"]["chief"] = "完全虚构" + "A" * 140
        second = deepcopy(first)
        second["cases"][0]["docs"]["admission"]["chief"] += "B"
        second["cases"][0]["docs"].pop("lab")
        old = self.save(first)
        new = self.save(second)
        changed = compare.cell(old, new, "SYN-A001", "F-ADM-CHIEF")
        self.assertEqual(changed["kind"], "evidence_changed")
        field = changed["anchors"][0]
        self.assertEqual(field["before"]["excerpt"], field["after"]["excerpt"])
        self.assertNotEqual(field["before"]["digest"], field["after"]["digest"])
        unavailable = compare.cell(old, new, "SYN-A001", "F-LAB-TEST")
        lab = next(row for row in unavailable["anchors"] if row["path"] == "lab")
        self.assertEqual(lab["before"]["state"], "document_present")
        self.assertEqual(lab["after"]["state"], "document_absent")

    def test_legacy_archives_remain_intact_and_mismatched_versions_or_pins_conflict(self):
        old = self.save(intake.example())
        new = self.save(intake.example(True))
        legacy = deepcopy(old["report"])
        legacy.pop("observation_schema")
        legacy.pop("observation_rules")
        legacy.pop("report_digest")
        for case in legacy["cases"]:
            case.pop("observations")
        legacy["report_digest"] = intake.digest(legacy)
        with app.database() as conn:
            conn.execute("UPDATE intake_archives SET report=?, report_digest=?, observation_schema=NULL WHERE id=1",
                         (intake.canonical(legacy), legacy["report_digest"]))
            saved = intake.load(conn, "I-1")
            self.assertEqual(saved["report"]["report_digest"], legacy["report_digest"])
            self.assertFalse(intake.history(conn)[1]["comparable"])
            with self.assertRaises(intake.IntakeConflict):
                compare.compare(saved, new)
        old["report"]["rule_digest"] = "changed"
        with self.assertRaises(intake.IntakeConflict):
            compare.compare(old, new)
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                compare.pair_request(conn, {"before":"I-1","after":"I-2","digest":"stale"}, pinned=True)

    def test_disjoint_cohorts_are_empty_not_zero_rate(self):
        first = self.save(intake.example())
        source = intake.example(True)
        for case in source["cases"]:
            case["id"] = case["id"].replace("SYN-A", "SYN-B")
        second = self.save(source)
        report = compare.compare(first,second)
        self.assertEqual(report["cohort"]["total_cells"],0)
        self.assertEqual(len(report["cohort"]["added"]),4)
        self.assertEqual(len(report["cohort"]["removed"]),4)
        self.assertIsNone(report["both_evaluable"]["before_rate"])
        self.assertIsNone(report["coverage"]["after"]["coverage"])

    def test_demo_atomic_and_idempotent_with_concurrent_retries(self):
        def simulate(example):
            if example:
                raise ValueError("unexpected second file")
            return baseline
        baseline = intake.example()
        with patch.object(intake,"example",side_effect=lambda followup: simulate(followup)):
            with self.assertRaises(ValueError):
                with app.database() as conn:
                    compare.demo(conn,"first")
        with app.database() as conn:
            self.assertEqual(intake.history(conn), [])
        def demo(n):
            with app.database() as conn:
                return compare.demo(conn, f"time-{n}")
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(list(pool.map(demo,range(3))), [{"before":"I-1","after":"I-2"}]*3)
