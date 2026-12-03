import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import app
from engine import analyze_case


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, app, "DATABASE", app.DATABASE)
        app.DATABASE = Path(temp.name)/"queue.sqlite3"
        app.init_db()

    def test_filtered_rows_are_sorted_and_match_finding_level(self):
        queue = app.review_queue({})
        expected = {f["id"] for case in app.CASES.values() for f in analyze_case(case)["findings"]}
        self.assertEqual(expected, {row["finding_id"] for row in queue["rows"]})
        self.assertEqual(len(expected), queue["total"])
        rank = {"high":0,"medium":1,"low":2}
        order = [(rank[r["severity"]],r["case_id"],r["rule_id"]) for r in queue["rows"]]
        self.assertEqual(sorted(order),order)
        row = queue["rows"][0]
        scope = {k:row[k] for k in ("dept","severity","layer")}
        subset = app.review_queue(scope)
        self.assertEqual(subset["rows"],[r for r in queue["rows"] if all(r[k]==v for k,v in scope.items())])
        self.assertEqual(subset["case_count"],len({r["case_id"] for r in subset["rows"]}))
        self.assertEqual(queue["digest"],app.review_queue({})["digest"])
        self.assertNotEqual(queue["digest"],subset["digest"])
        for illegal in ({"dept":"虚构未知科室"},{"severity":"all"},{"layer":"pending"}):
            with self.assertRaises(ValueError): app.review_queue(illegal)

    def test_overview_counts_only_unresolved_risk_for_prioritization(self):
        open_rows = app.review_queue({})["rows"]
        case_id = next(row["case_id"] for row in open_rows if row["severity"]=="high" and any(
            other["case_id"]==row["case_id"] and other["severity"]!="high" for other in open_rows))
        for row in open_rows:
            if row["case_id"]==case_id and row["severity"]=="high":
                app.decision_change(case_id,row["finding_id"],"accepted","")
        case = next(c for c in app.stored_case_rows() if c["id"]==case_id)
        self.assertGreater(case["summary"]["high"],0)
        self.assertGreater(case["states"]["pending"],0)
        self.assertFalse(case["pending_risk"].get("high"))
        self.assertEqual(sum(case["pending_risk"].values()),case["states"]["pending"])

    def test_current_decisions_restore_stale_evidence_and_export_scope(self):
        initial=app.review_queue({"dept":"骨科"})
        row=initial["rows"][0]
        key=row["finding_id"]
        app.decision_change(row["case_id"],key,"accepted","")
        after=app.review_queue({"dept":"骨科"})
        self.assertEqual(initial["total"]-1,after["total"])
        self.assertNotIn(key,[r["finding_id"] for r in after["rows"]])
        self.assertNotEqual(initial["digest"],after["digest"])
        with app.database() as con:
            con.execute("UPDATE audit SET record_digest='old' WHERE finding_id=?",(key,))
        stale=app.review_queue({"dept":"骨科"})
        flagged=[r for r in stale["rows"] if r["finding_id"]==key]
        self.assertEqual(len(flagged),1)
        self.assertTrue(flagged[0]["stale"])
        self.assertNotEqual(stale["digest"],initial["digest"])
        app.decision_change(row["case_id"],key,"appealed","合成文书解释已登记")
        self.assertEqual(after["rows"],app.review_queue({"dept":"骨科"})["rows"])
        restored=app.decision_change(row["case_id"],key,"pending","")
        report=app.review_queue({"dept":"骨科","severity":row["severity"]})
        self.assertEqual(next(r for r in report["rows"] if r["finding_id"]==key)["event_id"],restored["id"])
        data=list(csv.reader(StringIO(app.csv_bytes(app.queue_csv(report)).decode("utf-8-sig"))))
        self.assertEqual(report["total"],len(data)-4)
        self.assertEqual(data[2][1],report["digest"])
        self.assertNotIn("合成文书解释已登记",str(data))
        self.assertNotIn("excerpt",str(report["rows"]))
        self.assertTrue(all(line[1]=="骨科" for line in data[4:]))
