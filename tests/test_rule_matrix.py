"""Independently labeled synthetic probes for every shipped quality rule."""

from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import unittest

from engine import analyze_case, get_case
from rules import RULES


REQUIRED_FIELDS = (
    ("meta", "CASE", "dept ward age sex admit_at discharge_at"),
    ("admission", "ADM", "chief illness past surgery_history allergy personal family physical temperature pulse "
                         "breath pressure specialty tests diagnosis onset_at clinician created_at"),
    ("course", "CRS", "features plan differential clinician created_at"),
    ("procedure", "PRC", "planned performed side started_at ended_at consent_at complication clinician created_at"),
    ("lab", "LAB", "test specimen sample_at report_at result_value result_unit recorded_by"),
    ("discharge", "DSC", "reason diagnosis hospital_course instructions review_plan status actual_discharge "
                        "clinician created_at"),
)
TIMESTAMP_FIELDS = (
    ("meta", "CASE", "discharge_at"),
    ("admission", "ADM", "created_at onset_at"),
    ("course", "CRS", "created_at"),
    ("procedure", "PRC", "created_at started_at ended_at consent_at"),
    ("lab", "LAB", "sample_at report_at"),
    ("discharge", "DSC", "created_at actual_discharge"),
)


def synthetic_probes(clean):
    def relative_to_admit(hours):
        arrival = datetime.fromisoformat(clean["meta"]["admit_at"])
        return (arrival + timedelta(hours=hours)).isoformat(timespec="minutes")

    for document, prefix, fields in REQUIRED_FIELDS:
        for field in fields.split():
            path = f"{document}.{field}"
            yield f"F-{prefix}-{field.upper()}", path, {path: "　 "}
    for document, prefix in (("admission", "ADM"), ("course", "CRS"), ("discharge", "DSC")):
        yield f"F-DOC-{prefix}", document, {document: None}
    for document, prefix, fields in TIMESTAMP_FIELDS:
        for field in fields.split():
            path = f"{document}.{field}"
            yield f"F-{prefix}-{field.upper()}_FORMAT", path, {path: "2026-02-30T08:00"}

    yield "F-CASE-DATE_FORMAT", "meta.admit_at", {"meta.admit_at": "2026-02-30T08:00"}
    yield "F-ADM-DEADLINE", "admission.created_at", {"admission.created_at": relative_to_admit(25)}
    yield "F-CRS-DEADLINE", "course.created_at", {"course.created_at": relative_to_admit(9)}
    yield "F-CASE-AGE_RANGE", "meta.age", {"meta.age": 131, "admission.age": 131}
    yield "F-ADM-PRESSURE_FORMAT", "admission.pressure", {"admission.pressure": "118-76"}

    for ident, anchor, changed, value in (
        ("C-AGE", "meta.age", "admission.age", 111),
        ("C-SEX", "meta.sex", "admission.sex", "女"),
        ("C-ADM_CRS_SIDE", "admission.side", "admission.side", "右侧"),
        ("C-PRC_DSC_SIDE", "discharge.procedure_side", "discharge.procedure_side", "右侧"),
        ("C-CRS_DSC_SIDE", "course.side", "discharge.side", "右侧"),
        ("C-ADM_CRS_ALLERGY", "admission.allergy", "course.allergy", "模拟记录 A"),
        ("C-ADM_DSC_ALLERGY", "admission.allergy", "discharge.allergy", "模拟记录 B"),
        ("C-PLANNED_PRC", "procedure.planned", "procedure.planned", "模拟操作 B"),
        ("C-PRC_DSC_NAME", "procedure.performed", "discharge.procedure_performed", "模拟操作 C"),
        ("C-DSC_DATETIME", "meta.discharge_at", "discharge.actual_discharge", relative_to_admit(35)),
        ("C-ADM_DONE_EARLY", "admission.created_at", "admission.created_at", relative_to_admit(-1)),
        ("C-CRS_EARLY", "course.created_at", "course.created_at", relative_to_admit(-1)),
        ("C-PRC_ORDER", "procedure.ended_at", "procedure.ended_at", relative_to_admit(11.5)),
        ("C-CONSENT_ORDER", "procedure.started_at", "procedure.consent_at", relative_to_admit(12.5)),
        ("C-LAB_ORDER", "lab.report_at", "lab.report_at", relative_to_admit(0.25)),
        ("C-ONSET_ORDER", "meta.admit_at", "admission.onset_at", relative_to_admit(1)),
        ("C-LAB-RESULT_VALUE", "course.result_value", "course.result_value", "99.1"),
        ("C-LAB-RESULT_UNIT", "course.result_unit", "course.result_unit", "另一演示单位"),
        ("C-DX-TRACE", "course.reference", "course.reference", ""),
        ("C-DX-CHANGE", "discharge.hospital_course", "discharge.diagnosis", "模拟文书分类变更"),
        ("C-PRC-RECORD", "discharge.operation_performed", "procedure", None),
    ):
        yield ident, anchor, {changed: value}

    yield "C-PRC_BEFORE_ADM", "procedure.started_at", {
        "procedure.started_at": relative_to_admit(-1), "procedure.consent_at": relative_to_admit(-2),
    }
    yield "C-DSC_BEFORE_PRC", "meta.discharge_at", {
        "meta.discharge_at": relative_to_admit(12.75), "discharge.actual_discharge": relative_to_admit(12.75),
    }
    yield "C-DSC_BEFORE_ADM", "meta.discharge_at", {
        "meta.discharge_at": relative_to_admit(-1), "discharge.actual_discharge": relative_to_admit(-1),
        "procedure": None, "discharge.operation_performed": "否",
    }


class RuleMatrixTests(unittest.TestCase):
    def test_probe_inventory_matches_rule_inventory(self):
        probes = synthetic_probes(get_case("RX-005"))
        expected = Counter(ident for ident, _, _ in probes)
        self.assertTrue(all(count == 1 for count in expected.values()))
        self.assertEqual(Counter(rule["id"] for rule in RULES), expected)

    def test_each_independent_probe_fires_only_its_target_and_locates_evidence(self):
        clean = get_case("RX-005")
        self.assertEqual(analyze_case(clean)["findings"], [])
        for expected, anchor, patch in synthetic_probes(clean):
            with self.subTest(rule=expected):
                record = deepcopy(clean)
                for path, value in patch.items():
                    document, separator, field = path.partition(".")
                    if separator:
                        section = record["meta"] if document == "meta" else record["docs"][document]
                        section[field] = value
                    else:
                        record["docs"].pop(document)
                findings = analyze_case(record)["findings"]
                self.assertEqual([finding["rule_id"] for finding in findings], [expected])
                self.assertEqual(findings[0]["evidence"][0]["path"], anchor)


if __name__ == "__main__":
    unittest.main()
