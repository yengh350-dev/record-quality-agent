from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
from engine import analyze_case, get_case, record_digest
import recheck
import taskdesk


class TaskDeskTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        override = patch.object(app, "DATABASE", Path(workspace.name) / "items.sqlite3")
        override.start()
        self.addCleanup(override.stop)
        app.init_db()
        self.now = datetime(2026,11,26,13,tzinfo=timezone.utc)
        self.serial = 0

    def import_case(self, case_id="RX-001",rule_id="C-PRC_DSC_SIDE"):
        key = app.record_runs([analyze_case(get_case(case_id))],"single")
        snapshot = app.run_detail(key)
        with app.database() as conn:
            return taskdesk.import_issues(conn,snapshot,self.now.isoformat(),case_id,f"{case_id}:{rule_id}")

    def archive(self, case_id, edits):
        case = get_case(case_id)
        evidence = recheck.compare(case_id,edits,record_digest(case))
        with app.database() as conn:
            return recheck.save(conn,evidence,recheck.digest(evidence),self.now.isoformat())["key"]

    def command(self,key,action,revision,actor="review",**extras):
        self.serial += 1
        payload = {"action":action,"revision":revision,"actor":actor,
                   "request_key":f"test-command-{self.serial:012}",**extras}
        return self.execute(key,payload)

    def execute(self,key,payload):
        with app.database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return taskdesk.transition(conn,key,payload,self.now)

    def live_detail(self,key):
        with app.database() as conn:
            return taskdesk.detail(conn,taskdesk.lookup(conn,key),self.now)

    def processing(self,key):
        self.command(key,"assign",1,assignee="desk-a")
        self.command(key,"start",2,actor="desk-a")

    def test_repeat_import_uses_original_frozen_snapshot(self):
        one = self.import_case()
        repeated = self.import_case()
        self.assertEqual(one["created"],["T-1"])
        self.assertEqual(repeated["existing"],["T-1"])
        self.assertNotEqual(one["run_key"],repeated["run_key"])
        task = self.live_detail("T-1")
        self.assertEqual(task["run_key"],one["run_key"])
        self.assertEqual(len(task["history"]),1)
        self.assertEqual(task["finding"]["evidence"][0]["path"],"discharge.procedure_side")

    def test_close_requires_pass_return_and_reopen_preserve_history(self):
        key = self.import_case()["created"][0]
        self.processing(key)
        with self.assertRaises(ValueError):
            self.command(key,"block",3,actor="desk-a")
        self.command(key,"block",3,actor="desk-a",note="模拟记录待回查")
        self.command(key,"unblock",4,actor="desk-a")
        incomplete = self.archive("RX-001",{"discharge.procedure_side":""})
        pending = self.command(key,"submit",5,actor="desk-a",recheck_key=incomplete)["task"]
        self.assertEqual(pending["proof"]["after"]["state"],"unassessable")
        with self.assertRaises(recheck.RecheckConflict):
            self.command(key,"close",6)
        self.command(key,"return",6,note="比较字段尚未补全")
        related_high = self.archive("RX-001",dict(recheck.DEMO))
        pending = self.command(key,"submit",7,actor="desk-a",recheck_key=related_high)["task"]
        self.assertEqual(pending["proof"]["after"]["state"],"pass")
        self.assertTrue(pending["proof"]["new_high"])
        with self.assertRaises(recheck.RecheckConflict):
            self.command(key,"close",8)
        self.command(key,"return",8,note="副本新增高风险发现")
        good = self.archive("RX-001",{"discharge.procedure_side":"左侧"})
        self.command(key,"submit",9,actor="desk-a",recheck_key=good)
        self.assertEqual(self.command(key,"close",10)["task"]["status"],"closed")
        reopened = self.command(key,"reopen",11,note="演练重新核对")["task"]
        self.assertEqual(reopened["status"],"open")
        self.assertIsNone(reopened["assignee"])
        self.assertIsNone(reopened["recheck_key"])
        self.assertEqual(reopened["history"][-2]["recheck_key"],good)
        self.assertEqual(reopened["history"][-1]["revision"],12)
        with app.database() as conn:
            linked = taskdesk.recheck_registrations(conn, good)
            self.assertEqual([event["action"] for event in linked["events"]], ["submit","close","reopen"])
            self.assertEqual(linked["events"][-1]["note"], "演练重新核对")
            self.assertEqual([event["action"] for event in taskdesk.recheck_registrations(conn, incomplete)["events"]], ["submit","return"])
            self.assertNotIn("events", recheck.load(conn, good))


    def test_not_applicable_and_wrong_case_archives_cannot_close(self):
        key = self.import_case("RX-003","C-LAB-RESULT_VALUE")["created"][0]
        self.processing(key)
        unrelated = self.archive("RX-001",{"discharge.procedure_side":"左侧"})
        with self.assertRaises(recheck.RecheckConflict):
            self.command(key,"submit",3,actor="desk-a",recheck_key=unrelated)
        different_test = self.archive("RX-003",{"course.test":"另一个演练检验项"})
        proof = self.command(key,"submit",3,actor="desk-a",recheck_key=different_test)["task"]["proof"]
        self.assertEqual(proof["after"]["state"],"not_applicable")
        self.assertFalse(proof["supports_close"])
        with self.assertRaises(recheck.RecheckConflict):
            self.command(key,"close",4)

    def test_stale_commands_and_identical_retry_insert_once(self):
        key = self.import_case()["created"][0]
        payload = {"revision":1,"request_key":"same-command-key-00001","actor":"review","action":"assign","assignee":"desk-a"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda command:self.execute(key,command),(payload,payload)))
        self.assertEqual(sorted(result["replayed"] for result in results),[False,True])
        self.assertEqual(len(self.live_detail(key)["history"]),2)
        with self.assertRaises(recheck.RecheckConflict):
            self.execute(key,{**payload,"assignee":"desk-b"})
        with self.assertRaises(recheck.RecheckConflict):
            self.execute(key,{**payload,"request_key":"different-key-2000"})
        with self.assertRaises(ValueError):
            self.command(key,"start",2,actor="desk-b")

    def test_schedule_preserves_existing_assignments_and_deadline_weights(self):
        jobs = [{"key":"T-1","duration":5,"due":4,"weight":9,"assignee":"desk-a"},
                {"key":"T-2","duration":12,"due":8,"weight":3,"assignee":None},
                {"key":"T-3","duration":2,"due":2,"weight":9,"assignee":None}]
        plan = taskdesk.schedule(jobs,{"desk-a":0,"desk-b":0})
        self.assertEqual(plan, taskdesk.schedule(list(reversed(jobs)),{"desk-a":0,"desk-b":0}))
        self.assertEqual(plan["objective"]["weighted_tardiness"],27)
        self.assertEqual([job["key"] for job in plan["lanes"][0]["work"]],["T-1"])
        self.assertEqual([job["key"] for job in plan["lanes"][1]["work"]],["T-3","T-2"])


if __name__ == "__main__":
    unittest.main()
