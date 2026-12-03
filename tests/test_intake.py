from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
from engine import CASES, analyze_case
import intake
from rules import RULES


def payload(bundle, **options):
    return {"synthetic_only": True, "bundle_json": json.dumps(bundle, ensure_ascii=False), **options}


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.bundle = intake.example()
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        override = patch.object(app, "DATABASE", Path(workspace.name) / "intake.sqlite3")
        override.start()
        self.addCleanup(override.stop)
        app.init_db()

    def test_preview_preserves_field_states_and_engine(self):
        report = intake.preview(payload(self.bundle))
        self.assertTrue(report["archive_eligible"])
        self.assertEqual(report["coverage"]["total"], len(RULES) * 4)
        self.assertEqual(report["coverage"]["pass"] + report["coverage"]["triggered"], report["coverage"]["evaluable"])
        self.assertEqual(report["coverage"]["total"] - report["coverage"]["not_applicable"], report["coverage"]["eligible"])
        self.assertEqual(report["mapping"], {"mapped":251, "absent":20, "null":1, "blank":3, "format":1})
        row = report["cases"][0]
        self.assertEqual(row["id"], "SYN-A001")
        fields = {field["path"]: field["state"] for group in row["documents"] for field in group["fields"]}
        self.assertEqual({path: fields[path] for path in ("meta.age","meta.admit_at","course.reference","admission.chief","lab.specimen")},
                         {"meta.age":"mapped","meta.admit_at":"format","course.reference":"null",
                          "admission.chief":"blank","lab.specimen":"absent"})
        for row in report["cases"]:
            source = next(case for case in self.bundle["cases"] if case["id"] == row["id"])
            engine = analyze_case({**source, "synthetic": True})
            self.assertEqual(row["findings"], engine["findings"])
            self.assertEqual(row["record_digest"], engine["record_digest"])

    def test_triage_counts_unique_case_rule_pairs_and_pins_current_rule_pack(self):
        report = intake.preview(payload(self.bundle))
        self.assertEqual(report["rule_digest"], intake.digest(RULES))
        self.assertEqual(report["triage"][0]["path"], "course")
        incidence = Counter()
        for case in report["cases"]:
            for blocker in case["blockers"]:
                incidence[blocker["path"], blocker["reason"]] += len(set(blocker["rules"]))
        self.assertEqual({(row["path"], row["reason"]): row["blocked_checks"] for row in report["triage"]}, incidence)
        altered = deepcopy(self.bundle)
        altered["cases"].reverse()
        self.assertEqual(report, intake.preview(payload(altered)))

    def test_structure_and_identity_errors_never_echo_rejected_values(self):
        self.bundle["cases"][0]["meta"].update({"age":False,"NAME_FROM_INPUT":"SENSITIVE_RAW_VALUE"})
        self.bundle["cases"][1]["docs"]["admission"]["chief"] = "姓名：SENSITIVE_CHIEF"
        self.bundle["cases"][2]["docs"]["admission"]["clinician"] = "SENSITIVE_STAFF"
        self.bundle["cases"][3]["meta"]["age"] = 123456789012345678
        report = intake.preview(payload(self.bundle))
        self.assertFalse(report["archive_eligible"])
        self.assertEqual(report["cases"], [])
        self.assertIsNone(report["coverage"]["coverage"])
        self.assertIsNone(report["report_digest"])
        output = intake.canonical(report)
        for sentinel in ("NAME_FROM_INPUT", "SENSITIVE_RAW_VALUE", "SENSITIVE_CHIEF", "SENSITIVE_STAFF", "123456789012345678"):
            self.assertNotIn(sentinel, output)
        self.assertEqual({issue["code"] for row in report["rejected"] for issue in row["issues"]},
                         {"wrong_type", "unsupported_field", "unsafe_value", "alias_required", "age_bounds"})
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                intake.save(conn, payload(self.bundle), "first")
        with app.database() as conn:
            self.assertEqual(intake.history(conn), [])

    def test_strict_parse_explicit_acknowledgment_and_duplicate_case_ids(self):
        for invalid in ('{"cases":[],"cases":[]}', '{"x":NaN}', '{bad}', '[' * 2000, ' ' * (intake.MAX_BYTES+1)):
            with self.subTest(invalid=invalid[:30]):
                with self.assertRaises(ValueError):
                    intake.preview({"synthetic_only": True, "bundle_json":invalid})
        with self.assertRaisesRegex(ValueError, "确认"):
            intake.preview(payload(self.bundle, synthetic_only=False))
        self.bundle["cases"][1]["id"] = self.bundle["cases"][0]["id"]
        report = intake.preview(payload(self.bundle))
        self.assertEqual(len(report["rejected"]), 2)
        self.assertEqual(len(report["cases"]), 2)
        self.assertEqual([row["issues"][0]["code"] for row in report["rejected"]], ["duplicate_id", "duplicate_id"])

    def test_stale_preview_conflicts_and_concurrent_retries_share_one_archive(self):
        original = payload(self.bundle, report_digest=intake.preview(payload(self.bundle))["report_digest"])
        changed = deepcopy(self.bundle)
        changed["cases"][0]["meta"]["ward"] = "模拟 9 病区"
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                intake.save(conn, payload(changed, report_digest=original["report_digest"]), "stale")

        def archive(n):
            with app.database() as conn:
                return intake.save(conn, original, f"time-{n}")

        with ThreadPoolExecutor(max_workers=4) as workers:
            outcomes = list(workers.map(archive, range(4)))
        for stored, _ in outcomes:
            self.assertEqual(stored, outcomes[0][0])
            self.assertEqual(stored["key"], "I-1")
        self.assertEqual(sum(created for _, created in outcomes), 1)
        with app.database() as conn:
            self.assertEqual(len(intake.history(conn)), 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM run_sessions").fetchone()[0], 0)
        self.assertFalse(any(row["id"].startswith("SYN-") for row in app.stored_case_rows()))
        self.assertNotIn("SYN-A001", CASES)

    def test_archive_detects_payload_corruption(self):
        values = payload(self.bundle, report_digest=intake.preview(payload(self.bundle))["report_digest"])
        with app.database() as conn:
            archive, _ = intake.save(conn, values, "time")
            conn.execute("UPDATE intake_archives SET report=replace(report, 'SYN-A001', 'SYN-A999')")
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                intake.load(conn, archive["key"])
