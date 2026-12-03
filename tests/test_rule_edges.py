"""Evidence-focused checks using copies of the clean synthetic records."""

from copy import deepcopy
from datetime import datetime, timedelta
import unittest

from engine import analyze_case, get_case


class RuleEdgeTests(unittest.TestCase):
    def assert_findings(self, case, *expected_ids):
        findings = analyze_case(case)["findings"]
        self.assertCountEqual([row["rule_id"] for row in findings], expected_ids)
        return {row["rule_id"]: row for row in findings}

    def test_deadline_cutoffs_and_traceable_sources(self):
        cases = (
            ("admission", 24, "F-ADM-DEADLINE", "B17", "第十七条"),
            ("course", 8, "F-CRS-DEADLINE", "B22", "第二十二条"),
        )
        for document, hours, rule_id, source_id, clause in cases:
            case = deepcopy(get_case("RX-005"))
            arrival_text = case["meta"]["admit_at"]
            cutoff = datetime.fromisoformat(arrival_text) + timedelta(hours=hours)
            for seconds in (-1, 0, 0.000001, 1):
                with self.subTest(document=document, seconds_from_cutoff=seconds):
                    completion = (cutoff + timedelta(seconds=seconds)).isoformat()
                    case["docs"][document]["created_at"] = completion
                    if seconds <= 0:
                        self.assert_findings(case)
                        continue

                    row = self.assert_findings(case, rule_id)[rule_id]
                    self.assertEqual(row["id"], f"RX-005:{rule_id}")
                    self.assertEqual((row["layer"], row["severity"]), ("form", "high"))
                    self.assertEqual(row["source_id"], source_id)
                    self.assertEqual(row["source"]["kind"], "公开规范")
                    self.assertIn(clause, row["source"]["clause"])
                    self.assertEqual(row["source"]["url"], (
                        "https://www.nhc.gov.cn/wjw/gfxwj/201002/79d42b9c8b3f47ee91000d31de116784.shtml"
                    ))
                    paths = (f"{document}.created_at", "meta.admit_at")
                    self.assertEqual([anchor["path"] for anchor in row["evidence"]], list(paths))
                    for anchor, path, original in zip(row["evidence"], paths, (completion, arrival_text)):
                        section, field = path.split(".")
                        self.assertEqual((anchor["path"], anchor["document_id"], anchor["field_id"]),
                                         (path, section, field))
                        self.assertFalse(anchor["missing"])
                        self.assertEqual((anchor["start"], anchor["end"]), (0, len(original)))
                        self.assertEqual(anchor["excerpt"], original)

    def test_invalid_admission_time_does_not_create_temporal_findings(self):
        case = deepcopy(get_case("RX-005"))
        case["meta"]["admit_at"] = "无效时间"
        row = self.assert_findings(case, "F-CASE-DATE_FORMAT")["F-CASE-DATE_FORMAT"]
        self.assertEqual(row["source_id"], "DEMO-F")
        self.assertEqual(row["evidence"][0]["path"], "meta.admit_at")
        self.assertEqual(row["evidence"][0]["excerpt"], "无效时间")
        self.assertFalse(row["evidence"][0]["missing"])

    def test_invalid_completion_times_only_report_the_format_defect(self):
        case = deepcopy(get_case("RX-005"))
        for value in ("无效时间", "2026-10-06", "2026-02-30T16:00", "2026-10-06T16:00+08:00"):
            with self.subTest(value=value):
                case["docs"]["course"]["created_at"] = value
                row = self.assert_findings(case, "F-CRS-CREATED_AT_FORMAT")["F-CRS-CREATED_AT_FORMAT"]
                self.assertEqual(row["source_id"], "DEMO-F")
                self.assertEqual([anchor["excerpt"] for anchor in row["evidence"]], [value])
        case["docs"]["course"]["created_at"] = ""
        self.assert_findings(case, "F-CRS-CREATED_AT")

    def test_all_timestamp_fields_pin_format_findings_to_the_original_document(self):
        fields = (
            ("meta", "discharge_at", "F-CASE-DISCHARGE_AT_FORMAT"),
            ("admission", "created_at", "F-ADM-CREATED_AT_FORMAT"),
            ("admission", "onset_at", "F-ADM-ONSET_AT_FORMAT"),
            ("procedure", "created_at", "F-PRC-CREATED_AT_FORMAT"),
            ("procedure", "started_at", "F-PRC-STARTED_AT_FORMAT"),
            ("procedure", "ended_at", "F-PRC-ENDED_AT_FORMAT"),
            ("procedure", "consent_at", "F-PRC-CONSENT_AT_FORMAT"),
            ("lab", "sample_at", "F-LAB-SAMPLE_AT_FORMAT"),
            ("lab", "report_at", "F-LAB-REPORT_AT_FORMAT"),
            ("discharge", "created_at", "F-DSC-CREATED_AT_FORMAT"),
        )
        for document, field, rule_id in fields:
            with self.subTest(document=document, field=field):
                case = deepcopy(get_case("RX-005"))
                section = case["meta"] if document == "meta" else case["docs"][document]
                section[field] = "2026-10-06"
                row = self.assert_findings(case, rule_id)[rule_id]
                self.assertEqual([anchor["path"] for anchor in row["evidence"]], [f"{document}.{field}"])

    def test_discharge_time_compares_events_and_reserves_invalid_values_for_form_review(self):
        case = deepcopy(get_case("RX-005"))
        discharge = case["docs"]["discharge"]
        discharge["actual_discharge"] = "2026-10-07 20:00:00"
        self.assert_findings(case)
        discharge["actual_discharge"] = "2026-10-07 20:00:00,0"
        self.assert_findings(case)

        discharge["actual_discharge"] = "2026-10-07 20:00:01"
        row = self.assert_findings(case, "C-DSC_DATETIME")["C-DSC_DATETIME"]
        self.assertEqual([anchor["path"] for anchor in row["evidence"]],
                         ["meta.discharge_at", "discharge.actual_discharge"])

        discharge["actual_discharge"] = "2026-10-07"
        self.assert_findings(case, "F-DSC-ACTUAL_DISCHARGE_FORMAT")

    def test_missing_reference_uses_field_anchor_when_diagnosis_is_present(self):
        case = deepcopy(get_case("RX-005"))
        course = case["docs"]["course"]
        course["reference"] = "　 "
        original = deepcopy(case)

        row = self.assert_findings(case, "C-DX-TRACE")["C-DX-TRACE"]
        self.assertEqual(case, original)
        self.assertEqual(row["source_id"], "DEMO-Q")
        self.assertEqual(row["source"]["kind"], "模拟约定")
        absent, diagnosis = row["evidence"]
        self.assertEqual((absent["path"], absent["document"], absent["field"]),
                         ("course.reference", "首次病程记录", "判断依据记录"))
        self.assertTrue(absent["missing"])
        self.assertEqual((absent["start"], absent["end"]), (None, None))
        self.assertEqual(diagnosis["path"], "course.diagnosis")
        self.assertEqual(diagnosis["excerpt"], course["diagnosis"])

        course["diagnosis"] = ""
        self.assert_findings(case)

    def test_optional_material_only_flags_missing_declared_operation(self):
        case = deepcopy(get_case("RX-011"))
        self.assertNotIn("procedure", case["docs"])
        del case["docs"]["lab"]
        self.assert_findings(case)

        case["docs"]["discharge"]["operation_performed"] = "是"
        row = self.assert_findings(case, "C-PRC-RECORD")["C-PRC-RECORD"]
        declared, absent = row["evidence"]
        self.assertEqual((declared["path"], declared["excerpt"]), ("discharge.operation_performed", "是"))
        self.assertEqual((absent["path"], absent["document_id"], absent["field_id"]),
                         ("procedure", "procedure", ""))
        self.assertTrue(absent["missing"])
        self.assertEqual((absent["start"], absent["end"]), (None, None))

    def test_documented_change_and_unexplained_change(self):
        case = deepcopy(get_case("RX-017"))
        admission = case["docs"]["admission"]
        discharge = case["docs"]["discharge"]
        self.assertNotEqual(admission["diagnosis"], discharge["diagnosis"])
        discharge["hospital_course"] = "变更缘由：已复核合成检验报告，按报告修订模拟文书分类。"
        self.assert_findings(case)
        discharge["hospital_course"] = "已核对合成记录，变更原因为复核转述字段。"
        self.assert_findings(case)

        discharge["hospital_course"] = "已完成合成文书归档。"
        row = self.assert_findings(case, "C-DX-CHANGE")["C-DX-CHANGE"]
        self.assertEqual([(anchor["path"], anchor["excerpt"]) for anchor in row["evidence"]], [
            ("discharge.hospital_course", discharge["hospital_course"]),
            ("admission.diagnosis", admission["diagnosis"]),
            ("discharge.diagnosis", discharge["diagnosis"]),
        ])

    def test_negation_and_placeholders_do_not_resolve_diagnosis_change(self):
        case = deepcopy(get_case("RX-017"))
        discharge = case["docs"]["discharge"]
        for reason in ("未记录变更原因。", "变更原因：", "变更原因：待补充。", "变更缘由：未知，暂待复核。",
                       "变更原因：尚未填写。"):
            with self.subTest(reason=reason):
                discharge["hospital_course"] = reason
                self.assert_findings(case, "C-DX-CHANGE")
        discharge["hospital_course"] = ""
        row = self.assert_findings(case, "C-DX-CHANGE", "F-DSC-HOSPITAL_COURSE")["C-DX-CHANGE"]
        self.assertEqual(row["evidence"][0]["path"], "discharge.hospital_course")
        self.assertTrue(row["evidence"][0]["missing"])

    def test_lab_comparison_requires_same_normalized_test_and_preserves_original(self):
        case = deepcopy(get_case("RX-005"))
        course = case["docs"]["course"]
        course.update(test="  培训检验项　ａ  ", result_value="８．５", result_unit="  演示单位  ")
        self.assert_findings(case)

        course["result_value"] = "８．６"
        row = self.assert_findings(case, "C-LAB-RESULT_VALUE")["C-LAB-RESULT_VALUE"]
        self.assertEqual([(anchor["path"], anchor["excerpt"]) for anchor in row["evidence"]], [
            ("course.result_value", "８．６"),
            ("lab.result_value", "8.5"),
        ])

        course["test"] = "培训检验项 B"
        self.assert_findings(case)

    def test_age_range_limits_and_missing_value_are_distinct(self):
        examples = (
            (0, ()), (130, ()), ("３５", ()),
            (-1, ("F-CASE-AGE_RANGE",)), (131, ("F-CASE-AGE_RANGE",)),
            (35.5, ("F-CASE-AGE_RANGE",)), ("NaN", ("F-CASE-AGE_RANGE",)),
            ("130.0000000000000001", ("F-CASE-AGE_RANGE",)),
            (False, ("F-CASE-AGE_RANGE",)), (True, ("F-CASE-AGE_RANGE",)),
            (10 ** 400, ("F-CASE-AGE_RANGE",)),
            ("", ("F-CASE-AGE",)), (None, ("F-CASE-AGE",)),
        )
        for value, expected in examples:
            with self.subTest(value=value):
                case = deepcopy(get_case("RX-005"))
                case["meta"]["age"] = case["docs"]["admission"]["age"] = value
                self.assert_findings(case, *expected)

    def test_synthetic_marker_requires_boolean_true(self):
        for value in (1, "true", False, None):
            with self.subTest(value=value):
                case = deepcopy(get_case("RX-005"))
                case["synthetic"] = value
                with self.assertRaisesRegex(ValueError, "仅支持模拟病历"):
                    analyze_case(case)
