from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import date
from email.message import Message
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest

import app
from engine import analyze_case, evaluate, get_case, search_rules


class EngineTests(unittest.TestCase):
    def test_baseline_defects_and_exact_evidence(self):
        result = analyze_case(get_case("RX-001"))
        findings = {item["rule_id"]: item for item in result["findings"]}
        self.assertEqual(set(findings), {"C-PRC_DSC_SIDE", "C-DX-TRACE", "F-ADM-CHIEF"})
        anchors = findings["C-PRC_DSC_SIDE"]["evidence"]
        self.assertEqual([e["path"] for e in anchors], ["discharge.procedure_side", "procedure.side"])
        self.assertNotEqual(anchors[0]["excerpt"], anchors[1]["excerpt"])
        self.assertTrue(findings["F-ADM-CHIEF"]["evidence"][0]["missing"])

    def test_announcement_thresholds_on_frozen_data(self):
        result = evaluate()
        self.assertGreaterEqual(result["cases"], 20)
        self.assertGreaterEqual(result["layers"]["form"]["recall"], .90)
        self.assertGreaterEqual(result["layers"]["content"]["recall"], .80)
        self.assertLessEqual(result["layers"]["form"]["false_discovery"], .10)
        self.assertLessEqual(result["layers"]["content"]["false_discovery"], .15)
        self.assertGreaterEqual(result["location"], .90)
        self.assertEqual(result["citation_mapping"], 1.0)

    def test_negative_controls_and_rule_sources(self):
        for ident in ("RX-005", "RX-011", "RX-017", "RX-023", "RX-029"):
            with self.subTest(ident=ident):
                self.assertEqual(analyze_case(get_case(ident))["findings"], [])
        self.assertGreaterEqual(len(search_rules(layer="form")), 40)
        self.assertGreaterEqual(len(search_rules(layer="content")), 20)
        rule = search_rules("F-CRS-DEADLINE")[0]
        self.assertEqual(rule["params"]["hours"], 8)
        self.assertEqual(rule["source"]["kind"], "公开规范")
        self.assertIn("第十七条", search_rules("F-ADM-DEADLINE")[0]["source"]["clause"])
        self.assertIn("第十八条", search_rules("F-ADM-CHIEF")[0]["source"]["clause"])
        self.assertEqual(search_rules("C-LAB-RESULT_UNIT")[0]["source"]["kind"], "模拟约定")

    def test_synthetic_only(self):
        case = copy.deepcopy(get_case("RX-001"))
        case["synthetic"] = False
        with self.assertRaises(ValueError):
            analyze_case(case)

    def test_marker_false_positive_is_visible_as_known_limitation(self):
        case = copy.deepcopy(get_case("RX-017"))
        case["docs"]["discharge"]["hospital_course"] = "原判断按本节所述检查结果进行调整。"
        self.assertIn("C-DX-CHANGE", {x["rule_id"] for x in analyze_case(case)["findings"]})


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_database = app.DATABASE
        app.DATABASE = Path(self.temp.name) / "test.sqlite3"
        app.init_db()

    def tearDown(self):
        app.DATABASE = self.original_database
        self.temp.cleanup()

    def test_batch_idempotent_selection_and_preview(self):
        preview = app.batch_review(["RX-001", "RX-001", "RX-005"], preview=True)
        self.assertEqual(preview["cases"], 2)
        self.assertTrue(all(row["reviewed_at"] is None for row in app.stored_case_rows()))
        with self.assertRaises(KeyError):
            app.batch_review(["RX-001", "unknown"])
        self.assertTrue(all(row["reviewed_at"] is None for row in app.stored_case_rows()))
        app.batch_review(["RX-001", "RX-005"])
        self.assertEqual(sum(bool(row["reviewed_at"]) for row in app.stored_case_rows()), 2)

    def test_snapshot_preserves_detected_evidence_and_join_index(self):
        preview = app.batch_review(["RX-001", "RX-005"], preview=True)
        self.assertNotIn("run_key", preview)
        self.assertEqual(app.run_history({})["total"], 0)
        result = app.batch_review(["RX-001", "RX-001", "RX-005"])
        listing = app.run_history({"case_id": "rx-005", "kind": "batch", "limit": "1"})
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["runs"][0]["case_count"], 2)
        self.assertEqual(listing["runs"][0]["total"], 3)
        history = app.run_detail(result["run_key"])
        self.assertTrue(history["snapshot"]["synthetic"])
        self.assertEqual(history["payload_digest"],
                         sha256(app.canonical_json(history["snapshot"]).encode()).hexdigest())
        found = history["snapshot"]["cases"][0]["findings"][0]
        self.assertEqual([x["excerpt"] for x in found["evidence"]], ["右侧", "左侧"])
        app.decision_change("RX-001", found["id"], "accepted", "后续复核", None)
        self.assertEqual(app.run_detail(result["run_key"]), history)
        self.assertEqual(app.run_history({"case_id": "RX-003"})["total"], 0)

    def test_bad_snapshot_digest_is_rejected(self):
        key = app.record_runs([app.current_review("RX-001")], "single")
        with app.database() as conn:
            conn.execute("UPDATE run_sessions SET payload = 'changed'")
        with self.assertRaises(app.Conflict):
            app.run_detail(key)

    def test_old_database_is_migrated_without_reconstructing_evidence(self):
        app.DATABASE = Path(self.temp.name) / "legacy.sqlite3"
        result = analyze_case(get_case("RX-001"))
        with sqlite3.connect(app.DATABASE) as conn:
            conn.executescript("""
                CREATE TABLE runs(id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, rule_version TEXT NOT NULL,
                                  record_digest TEXT NOT NULL, total INTEGER NOT NULL, source TEXT NOT NULL, at TEXT NOT NULL);
                CREATE TABLE audit(id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, finding_id TEXT NOT NULL,
                                   decision TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL);
            """)
            conn.execute("INSERT INTO runs VALUES(1,'RX-001','older',?,3,'batch','2025-08-12T01:25:30Z')",
                         (result["record_digest"],))
            conn.execute("INSERT INTO audit VALUES(1,'RX-001',?,'accepted','旧反馈','2025-08-12T02:30:00Z')",
                         (result["findings"][0]["id"],))
        app.init_db()
        app.init_db()
        history = app.run_detail("L-1")
        self.assertFalse(history["snapshot_available"])
        self.assertNotIn("snapshot", history)
        self.assertEqual(app.run_history({})["runs"][0]["run_key"], "L-1")
        previous = app.current_review("RX-001")["findings"][0]["disposition"]
        self.assertEqual((previous["audit_scope"], previous["decision"]), ("legacy", "accepted"))
        self.assertTrue(app.batch_review(["RX-001"])["run_key"].startswith("Q-"))
        self.assertEqual(app.run_history({})["total"], 2)

    def test_audit_filter_pagination_and_export(self):
        finding = "RX-001:C-PRC_DSC_SIDE"
        app.decision_change("RX-001", finding, "accepted", "已核对")
        app.decision_change("RX-001", finding, "appealed", "待查编号")
        current_utc_day = app.timestamp()[:10]
        paged = app.audit_history({"limit": "1", "offset": "1"})
        self.assertEqual(paged["total"], 2)
        self.assertEqual(paged["events"][0]["decision"], "accepted")
        rows = app.audit_history({"q": "编号", "decision": "appealed", "since": current_utc_day}, exporting=True)
        self.assertEqual(rows["events"][0]["note"], "待查编号")
        self.assertEqual(rows["total"], 1)
        self.assertEqual(app.audit_history({"until":"2000-01-01"})["total"], 0)
        with self.assertRaises(ValueError):
            app.audit_history({"since": str(date(2026, 1, 1)), "until": "2025-12-31"})

    def test_cas_and_rule_version_bound_feedback(self):
        finding = "RX-001:C-PRC_DSC_SIDE"
        with self.assertRaises(app.Conflict):
            app.decision_change("RX-001", finding, "accepted", "", None, expected_rule_version="outdated")
        def review(n):
            try:
                return app.decision_change("RX-001", finding, "appealed", f"复核{n}", None)
            except app.Conflict:
                return None
        with ThreadPoolExecutor(max_workers=5) as pool:
            successful = [item for item in pool.map(review, range(10)) if item]
        self.assertEqual(len(successful), 1)
        self.assertTrue(successful[0]["record_digest"])
        with app.database() as conn:
            conn.execute("UPDATE audit SET rule_version = 'old'")
        restored = app.current_review("RX-001")["findings"][0]["disposition"]
        self.assertEqual((restored["audit_scope"], restored["decision"]), ("stale", "pending"))
        self.assertNotIn("复核", restored["note"])
        self.assertEqual(app.stored_case_rows()[0]["states"]["pending"], 3)
        updated = app.decision_change("RX-001", finding, "accepted", "", restored["id"])
        self.assertEqual(app.current_review("RX-001")["findings"][0]["disposition"]["id"], updated["id"])

    def test_audit_preserves_prior_events(self):
        finding = "RX-001:C-PRC_DSC_SIDE"
        app.decision_change("RX-001", finding, "accepted", "演示确认")
        with self.assertRaises(ValueError):
            app.decision_change("RX-001", finding, "appealed", "")
        changed = app.decision_change("RX-001", finding, "appealed", "演示说明")
        self.assertEqual(app.decisions("RX-001")[finding]["id"], changed["id"])
        self.assertEqual([r["decision"] for r in app.list_audit("RX-001")], ["appealed", "accepted"])

    def test_concurrent_feedback_writes_remain_unique(self):
        finding = "RX-001:C-PRC_DSC_SIDE"
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda n: app.decision_change(
                "RX-001", finding, "appealed", f"模拟试验 {n}",
            ), range(15)))
        self.assertEqual(len({item["id"] for item in results}), 15)
        self.assertEqual(len(app.list_audit("RX-001")), 15)

    def test_request_origin_and_body_type_for_writes(self):
        handler = object.__new__(app.Handler)
        handler.headers = Message()
        handler.headers["Host"] = "127.0.0.1:8012"
        handler.headers["Content-Type"] = "application/json"
        handler.headers["Origin"] = "http://127.0.0.1:8012"
        self.assertTrue(handler.allowed_request("POST"))
        handler.headers.replace_header("Origin", "https://outside.invalid")
        self.assertFalse(handler.allowed_request("POST"))
        del handler.headers["Origin"]
        handler.headers.replace_header("Content-Type", "text/plain")
        self.assertFalse(handler.allowed_request("POST"))

    def test_spreadsheet_cells_are_safe(self):
        self.assertIn("'=1", app.csv_bytes([["=1"]]).decode("utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
