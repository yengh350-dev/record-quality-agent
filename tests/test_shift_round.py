from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import app
import shift_book as book
import shift_round


class RoundTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr,app,"DATABASE",app.DATABASE)
        app.DATABASE=Path(temp.name)/"quality.db"
        app.init_db()
        scope={"dept":"骨科","severity":"","layer":""}
        self.omitted=next(r for r in app.review_queue(scope)["rows"] if r["severity"]=="high")
        self.decide(self.omitted,"accepted")
        report=app.review_queue(scope)
        self.key=self.write(book.freeze,{"scope":scope,"token":uuid4().hex,"shift":"早班","digest":report["digest"]},app.review_queue)["id"]
        self.decide(self.omitted,"pending")

    def write(self,func,*args):
        with app.database() as db:
            db.execute("BEGIN IMMEDIATE")
            return func(db,*args)

    def read(self):
        with app.database() as db:
            db.execute("BEGIN")
            entry=book.compare(db,self.key,app.scoped_findings,app.timestamp)
            return entry,shift_round.worklist(db,entry)

    @staticmethod
    def decide(item,action):
        return app.decision_change(item["case_id"],item["finding_id"],action,"")

    @staticmethod
    def form(item,action="hold",note="核对文书部位的原始字段"):
        return {**{k:item[k] for k in ("finding_id","rule_version","record_digest","event_id","marker_id")},
                "token":uuid4().hex,"note":note,"action":action}

    def save(self,body):
        return self.write(shift_round.save,self.key,body,book.compare,app.scoped_findings,app.timestamp)

    def test_priority_and_return_keep_original_receipt_and_audit(self):
        entry,work=self.read()
        item=work["ready"][0]
        self.assertEqual((item["finding_id"],item["source"]),(self.omitted["finding_id"],"added"))
        self.assertEqual([shift_round.rank(r) for r in work["ready"]],sorted(shift_round.rank(r) for r in work["ready"]))
        self.write(book.receive,self.key,{"digest":entry["current"]["digest"],"shift":"中班"},app.scoped_findings,app.timestamp)
        original=self.read()[0]
        held=self.form(item)
        self.save(held);self.save(held)
        entry,work=self.read()
        self.assertEqual(entry, {**original,"current":{**original["current"],"as_of":entry["current"]["as_of"]}})
        self.assertEqual([r["finding_id"] for r in work["held"]],[item["finding_id"]])
        self.assertNotEqual(work["ready"][0]["finding_id"],item["finding_id"])
        self.assertEqual(work["held"][0]["decision"],"pending")
        self.save(self.form(work["held"][0],"resume",""))
        with app.database() as db:
            log=shift_round.history(db,self.key,1,0)
            self.assertEqual((log["total"],log["items"][0]["action"]),(2,"resume"))
        self.assertEqual(self.read()[1]["ready"][0]["finding_id"],item["finding_id"])

    def test_changed_evidence_decision_and_parallel_submission(self):
        _,work=self.read()
        item=work["ready"][0]
        def compete(data):
            try: return self.save(data)["id"]
            except book.HandoverConflict: return "conflict"
        with ThreadPoolExecutor(2) as exe:
            values=list(exe.map(compete,[self.form(item),self.form(item)]))
        self.assertCountEqual(values,[1,"conflict"])
        active=self.read()[1]["held"][0]
        self.decide(item,"accepted")
        with self.assertRaises(book.HandoverConflict): self.save(self.form(active,"resume",""))
        self.assertEqual(self.read()[1]["held"],[])
        self.decide(item,"pending")
        repeat=self.read()[1]["ready"][0]
        self.assertEqual(repeat["marker_id"],0)
        for key,value in [("record_digest","a"*64),("rule_version","changed"),("finding_id","unknown")]:
            with self.assertRaises(book.HandoverConflict): self.save({**self.form(repeat),key:value})

    def test_note_validation_confined_to_selected_handover(self):
        _,work=self.read()
        item=work["ready"][0]
        for kwargs in ({"action":"x"},{"note":""},{"note":"x"*241},{"token":[]},{"finding_id":{}},{"marker_id":True},{"note":"a\x01b"}):
            with self.assertRaises(ValueError): self.save({**self.form(item),**kwargs})
        data=self.form(item)
        self.save(data)
        with self.assertRaises(book.HandoverConflict): self.save({**data,"note":"另一份便笺"})
        other=self.write(book.freeze,{"scope":self.read()[0]["sheet"]["scope"],"token":uuid4().hex,"shift":"值班",
                         "digest":app.review_queue(self.read()[0]["sheet"]["scope"])["digest"]},app.review_queue)["id"]
        with app.database() as db:
            entry=book.compare(db,other,app.scoped_findings,app.timestamp)
            self.assertFalse(shift_round.worklist(db,entry)["held"])
            self.assertEqual(shift_round.history(db,other,20,0)["total"],0)
