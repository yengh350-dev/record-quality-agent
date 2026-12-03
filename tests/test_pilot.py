from unittest import TestCase
from unittest.mock import patch

import engine
import pilot


class ClinicalPilotTests(TestCase):
    def test_reduced_sample_cannot_pass_both_layers(self):
        result = engine.evaluate()
        result["cases"] -= 1
        with patch.object(engine, "evaluate", return_value=result):
            self.assertEqual([c["passed"] for c in pilot.report()["checks"]], [False, False, True])

    def test_missed_or_extra_findings_fail_their_own_layer(self):
        result = engine.evaluate()
        result["layers"]["form"]["fp"] = 1
        result["layers"]["content"]["tp"] -= 1
        result["layers"]["content"]["fn"] = 1
        with patch.object(engine, "evaluate", return_value=result):
            self.assertEqual([c["passed"] for c in pilot.report()["checks"]], [False, False, True])

    def test_wrong_issues_with_equal_totals_fail(self):
        baseline = engine.record_digest(engine.get_case("RX-001"))
        comparison = pilot.recheck.compare("RX-001", pilot.recheck.DEMO, baseline)
        comparison["deltas"][0]["rule_id"] = "unrelated"
        with patch.object(pilot.recheck, "compare", return_value=comparison):
            self.assertFalse(pilot.check_revisions()["passed"])
