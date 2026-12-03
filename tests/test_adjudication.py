from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import adjudication as adj
import app
import intake
import intake_compare


class AdjudicationTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        env = patch.object(app, "DATABASE", Path(work.name) / "desk.sqlite3")
        env.start()
        self.addCleanup(env.stop)
        app.init_db()
        with app.database() as conn:
            self.room = adj.demo(conn, "room")
        self.tokens = self.room["tokens"]

    def read(self, role):
        with app.database() as conn:
            return adj.read(conn, self.tokens[role])

    def send(self, role, votes, revision=1):
        with app.database() as conn:
            return adj.submit(conn, {"token":self.tokens[role], "revision":revision,
                                    "votes":votes}, "ballot", lead=role=="lead")

    def open_lead(self):
        for role in ("a", "b"):
            current = self.read(role)
            self.send(role, current["teaching"])
        return self.read("lead")

    def test_real_role_boundaries_and_copyable_matrix(self):
        first, second = self.read("a"), self.read("b")
        self.assertEqual(first["snapshot_digest"], second["snapshot_digest"])
        with self.assertRaises(adj.SeatDenied):
            with app.database() as conn:
                adj.read(conn, "invalid")
        with self.assertRaises(adj.SeatDenied):
            with app.database() as conn:
                adj.submit(conn, {"token":self.tokens["a"], "revision":1, "votes":first["teaching"]}, "time", lead=True)
        with self.assertRaises(intake.IntakeConflict):
            self.send("lead", [dict(item) for item in first["teaching"]])
        private = deepcopy(first["teaching"])
        private[0]["note"] = "独立 A 的意见"
        self.send("a", private)
        self.assertEqual(self.read("b"), second)
        waiting = self.read("lead")
        self.assertEqual(waiting["state"], "waiting")
        self.assertNotIn("reviewers", waiting)
        self.assertNotIn("agreement", waiting)
        self.assertNotIn("teaching", waiting)
        self.send("b", second["teaching"])
        lead = self.read("lead")
        self.assertEqual(lead["state"], "adjudicate")
        self.assertEqual(lead["reviewers"]["a"]["votes"][0]["note"], "独立 A 的意见")
        self.assertEqual(lead["agreement"]["matches"],4)
        self.assertEqual(lead["agreement"]["paired"],7)
        self.assertEqual(lead["agreement"]["uncertain_pairs"],2)
        self.assertAlmostEqual(lead["agreement"]["kappa"],5/12)
        self.assertFalse(any(token in intake.canonical(lead) for token in self.tokens.values()))
        for role in ("a", "b"):
            seen = self.read(role)
            self.assertNotIn("agreement", seen)
            self.assertNotIn("reviewers", seen)
            self.assertEqual(seen["state"],"submitted")

    def test_reason_obligation_validation_and_no_partial_votes(self):
        draft = self.read("a")["teaching"]
        with self.assertRaises(ValueError):
            self.send("a", draft[:-1])
        with self.assertRaises(ValueError):
            self.send("a", [*draft[:-1], draft[0]])
        draft[1]["note"] = " "
        with self.assertRaises(ValueError):
            self.send("a", draft)
        self.assertEqual(self.read("a")["revision"], 1)
        lead = self.open_lead()
        lead["teaching"][0]["note"] = ""
        with self.assertRaises(ValueError):
            self.send("lead", lead["teaching"])
        self.assertEqual(self.read("lead")["state"],"adjudicate")

    def test_atomic_retry_revision_and_export_guard(self):
        first = self.read("a")
        draft = first["teaching"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.send("a", draft), range(4)))
        self.assertTrue(all(value == results[0] for value in results))
        alternate = deepcopy(draft)
        alternate[0]["note"] = "变更了原来的理由"
        with self.assertRaises(intake.IntakeConflict):
            self.send("a",alternate)
        with self.assertRaises(intake.IntakeConflict):
            self.send("a",draft,revision=2)
        with self.assertRaises(adj.SeatDenied):
            with app.database() as conn:
                adj.export(conn,self.tokens["a"])
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                adj.export(conn,self.tokens["lead"])
        self.send("b",self.read("b")["teaching"])
        lead = self.read("lead")
        sealed = self.send("lead",lead["teaching"])
        self.assertEqual(sealed["state"],"sealed")
        with app.database() as conn:
            exported=adj.export(conn,self.tokens["lead"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM adjudication_ballots").fetchone()[0],3)
        expected=exported.pop("digest")
        self.assertEqual(intake.digest(exported),expected)
        self.assertEqual(exported["agreement"]["matches"],4)
        self.assertEqual(exported["adjudicated"]["votes"][4]["label"],"uncertain")
        self.assertFalse(any(token in intake.canonical(exported) for token in self.tokens.values()))

    def test_kappa_exact_undefined_and_negative_cases(self):
        ballot = lambda count,label: [{"id":f"E-{n}","label":label,"note":""} for n in range(count)]
        short = adj.agreement(ballot(4,"supports"),ballot(4,"supports"))
        self.assertEqual(short["kappa_reason"],"insufficient")
        self.assertEqual(short["observed"],1)
        degenerate = adj.agreement(ballot(5,"uncertain"),ballot(5,"uncertain"))
        self.assertEqual(degenerate["kappa_reason"],"degenerate")
        self.assertEqual(degenerate["uncertain_pairs"],5)
        first,second = ballot(6,"supports"),ballot(6,"needs_evidence")
        for i in range(3):
            first[i]["label"],second[i]["label"] = second[i]["label"],first[i]["label"]
        result = adj.agreement(first,second)
        self.assertEqual(result["kappa"],-1)
        self.assertEqual(result["matches"],0)

    def test_custom_selection_pins_and_freezes_source(self):
        with app.database() as conn:
            _,_,report=intake_compare.pair_request(conn,{"before":"I-1","after":"I-2"})
        request={"before":"I-1","after":"I-2","digest":report["digest"],
                 "selected":[{"case_id":report["rows"][0]["case_id"],"rule_id":report["rows"][0]["rule_id"]}]}
        with self.assertRaises(intake.IntakeConflict):
            with app.database() as conn:
                adj.create_from_request(conn,{**request,"digest":"stale"},"room")
        with app.database() as conn:
            created=adj.create_from_request(conn,request,"room")
            conn.execute("UPDATE intake_archives SET report='{}' WHERE id=1")
        with app.database() as conn:
            loaded=adj.read(conn,created["tokens"]["a"])
        self.assertEqual(len(loaded["snapshot"]["items"]),1)
        self.assertEqual(loaded["snapshot"]["comparison_digest"],report["digest"])
        self.assertIsNone(loaded["teaching"])
