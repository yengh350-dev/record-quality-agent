from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import app
import shift_book as book


class ShiftBookTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, app, "DATABASE", app.DATABASE)
        app.DATABASE = Path(temp.name)/"local.sqlite"
        app.init_db()
        self.scope = {"dept":"骨科","severity":"high","layer":""}

    def write(self, operation, *args):
        with app.database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return operation(conn,*args)

    def payload(self, scope=None):
        q = app.review_queue(scope or self.scope)
        return {"scope":q["scope"], "digest":q["digest"], "shift":"早班", "token":"request-123456789"}

    def freeze(self, payload):
        return self.write(book.freeze,payload,app.review_queue)["id"]

    def read(self, key):
        with app.database() as conn:
            conn.execute("BEGIN")
            return book.compare(conn,key,app.scoped_findings,app.timestamp)

    def receive(self, key, payload):
        return self.write(book.receive,key,payload,app.scoped_findings,app.timestamp)["id"]

    @staticmethod
    def decide(row, decision):
        return app.decision_change(row["case_id"],row["finding_id"],decision,"合成对照" if decision=="appealed" else "")

    def test_reconcile_additions_restored_decisions_scope_and_receipt_history(self):
        initial = app.review_queue(self.scope)["rows"]
        self.decide(initial[-1],"accepted")
        key=self.freeze(self.payload())
        before=self.read(key)
        first,second=before["sheet"]["rows"][:2]
        self.decide(first,"appealed")
        self.decide(second,"accepted")
        self.decide(second,"pending")
        self.decide(initial[-1],"pending")
        other=next(r for r in app.review_queue({})["rows"] if r["dept"] != "骨科")
        self.decide(other,"accepted")
        after=self.read(key)
        self.assertEqual(after["sheet"],before["sheet"])
        groups=after["current"]["groups"]
        self.assertEqual([(r["finding_id"],r["decision"]) for r in groups["registered"]],[(first["finding_id"],"appealed")])
        self.assertEqual([r["finding_id"] for r in groups["added"]],[initial[-1]["finding_id"]])
        self.assertTrue(next(r["event_changed"] for r in groups["pending"] if r["finding_id"]==second["finding_id"]))
        self.assertEqual(len(groups["pending"])+len(groups["registered"]),before["sheet"]["total"])
        with self.assertRaises(book.HandoverConflict):
            self.receive(key,{"digest":before["current"]["digest"],"shift":"夜班"})
        data={"digest":after["current"]["digest"],"shift":"夜班"}
        self.assertEqual(self.receive(key,data),key)
        self.decide(first,"pending")
        self.assertEqual(self.receive(key,data),key)
        end=self.read(key)
        self.assertEqual(end["receipt"]["groups"],groups)
        self.assertEqual(end["current"]["groups"]["registered"],[])
        with self.assertRaises(book.HandoverConflict):
            self.receive(key,{**data,"shift":"中班"})

    def test_changed_version_and_missing_finding_never_count_as_decided(self):
        key=self.freeze(self.payload())
        sample=self.read(key)
        current=deepcopy(sample["current"]["groups"]["pending"])
        lost=current.pop()
        current[0]["record_digest"]="updated-record"
        groups=book.reconcile(sample["sheet"],current)
        self.assertEqual({r["finding_id"] for r in groups["unmatched"]},{lost["finding_id"],current[0]["finding_id"]})
        self.assertEqual(groups["added"],[current[0]])
        self.assertFalse(groups["registered"])

    def test_legacy_decision_has_no_evidence_version(self):
        key=self.freeze(self.payload())
        row=self.read(key)["sheet"]["rows"][0]
        self.decide(row,"accepted")
        with app.database() as conn:
            conn.execute("UPDATE audit SET record_digest=NULL WHERE finding_id=?",(row["finding_id"],))
        groups=self.read(key)["current"]["groups"]
        self.assertEqual(groups["registered"],[])
        self.assertEqual([r["finding_id"] for r in groups["unmatched"]],[row["finding_id"]])

    def test_concurrent_saves_retry_stale_and_corruption(self):
        payload=self.payload()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(self.freeze,[payload,payload])),["H-1","H-1"])
        with self.assertRaises(book.HandoverConflict):
            self.freeze({**payload,"shift":"夜班"})
        self.decide(app.review_queue(self.scope)["rows"][0],"accepted")
        with self.assertRaises(book.HandoverConflict):
            self.freeze({**payload,"token":"different-request"})
        record=self.read("H-1")["current"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            def save(shift):
                try:
                    return self.receive("H-1",{"digest":record["digest"],"shift":shift})
                except book.HandoverConflict:
                    return "conflict"
            self.assertCountEqual(pool.map(save,["早班","中班"]),["H-1","conflict"])
        with app.database() as conn:
            conn.execute("UPDATE shift_handovers SET receipt='{}' WHERE id=1")
        with self.assertRaises(book.HandoverConflict): self.read("H-1")
        with app.database() as conn:
            conn.execute("UPDATE shift_handovers SET frozen='{}' WHERE id=1")
        with self.assertRaises(book.HandoverConflict): self.read("H-1")

    def test_empty_shift_and_invalid_requests(self):
        scope={**self.scope,"layer":"form"}
        for row in app.review_queue(scope)["rows"]: self.decide(row,"accepted")
        payload=self.payload(scope)
        key=self.freeze(payload)
        self.assertEqual(self.read(key)["sheet"]["total"],0)
        for invalid in ({"shift":[]},{"scope":{}},{"scope":{**scope,"layer":[1]}},{"digest":"no"},{"token":""}):
            with self.assertRaises(ValueError): self.freeze({**payload,**invalid})
        with self.assertRaises(KeyError): self.read("H-00")
        with self.assertRaises(KeyError): self.read("H-333333")
        with app.database() as conn:
            self.assertEqual(book.list_entries(conn,1,1)["items"],[])
