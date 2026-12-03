"""Build the distributable fixture set without importing or calling the engine."""
from datetime import datetime, timedelta
import json
from pathlib import Path

ROOT = Path(__file__).parent
DEPTS = ["骨科", "普外科", "康复医学科", "全科医学科"]
VALID_CONTROLS = {"RX-005", "RX-011", "RX-017", "RX-023", "RX-029"}


def baseline(index):
    base = datetime(2026, 10, 1 + (index % 19), 8)
    def dt(hours):
        return (base + timedelta(hours=hours)).isoformat(timespec="minutes")
    code = f"RX-{index:03d}"
    dept = DEPTS[(index - 1) % len(DEPTS)]
    sex = ["女", "男"][index % 2]
    age = 30 + index % 50
    side = ["右侧", "左侧"][index % 2]
    issue = ["活动受限", "局部不适", "复查待评估", "症状记录待整理"][index % 4]
    operation = "模拟操作 A"
    allergy = "本演示记录未填写阳性过敏史"
    dx = f"演示文书归类 · {issue}"
    clinician = f"模拟医师 {chr(65 + index % 6)}"
    doc = {
        "id": code, "synthetic": True, "label": f"合成住院案例 {index:02d}",
        "description": f"{dept} · {issue}", "meta": {
            "dept": dept, "ward": f"模拟 {index % 4 + 1} 病区", "age": age, "sex": sex,
            "admit_at": dt(0), "discharge_at": dt(36),
        }, "docs": {
            "admission": {
                "clinician": clinician, "created_at": dt(1), "age": age, "sex": sex,
                "chief": f"{side}{issue}约四天。", "onset_at": dt(-96), "side": side,
                "illness": f"教学病例演示：{side}出现{issue}。入院前事件均为合成记录。",
                "past": "既往史由模拟表单确认。", "surgery_history": "模拟表单未记录既往操作。",
                "allergy": allergy, "personal": "本节为合成个人史。", "family": "本节为合成家族史。",
                "physical": "演示场景记录体位及一般情况。", "temperature": "36.6", "pulse": "76",
                "breath": "18", "pressure": "118/76", "specialty": f"图例标记：{side}。",
                "tests": "已在模拟检验报告页给出对应来源。", "diagnosis": dx,
            }, "course": {
                "clinician": clinician, "created_at": dt(2), "features": f"{side}{issue}，拟复核记录来源。",
                "differential": "已记录备选文书判断，交由模拟科室复核。", "plan": "查验原记录并完成资料归档。",
                "diagnosis": dx, "side": side, "allergy": allergy,
                "reference": "依据模拟入院记录的现病史与查体字段。", "test": "培训检验项 A",
                "result_value": f"{8 + index / 10:.1f}", "result_unit": "演示单位",
            }, "lab": {
                "test": "培训检验项 A", "specimen": "模拟标本", "sample_at": dt(0.5),
                "report_at": dt(1.5), "result_value": f"{8 + index / 10:.1f}", "result_unit": "演示单位",
                "recorded_by": "模拟检验员",
            }, "procedure": {
                "clinician": clinician, "created_at": dt(14), "planned": operation, "performed": operation, "side": side,
                "consent_at": dt(11), "started_at": dt(12), "ended_at": dt(13), "complication": "演示操作已记录。",
            }, "discharge": {
                "clinician": clinician, "created_at": dt(37), "reason": issue, "diagnosis": dx, "side": side,
                "hospital_course": "已完成模拟记录的归档与回顾。", "instructions": "此处仅演示文书要素。",
                "review_plan": "按模拟工作流完成记录复核。", "status": "演示流程已完成",
                "actual_discharge": dt(36), "allergy": allergy, "procedure_performed": operation,
                "procedure_side": side, "operation_performed": "是",
            },
        },
    }
    return doc, dt


# Each expected finding identifies a rule and its primary anchor. Do not calculate it from engine output.
def fixture(index):
    row, dt = baseline(index)
    side = row["docs"]["admission"]["side"]
    opposite = "左侧" if side == "右侧" else "右侧"
    cases = {
        1: [("admission.chief", "", "F-ADM-CHIEF"), ("discharge.procedure_side", opposite, "C-PRC_DSC_SIDE"), ("course.reference", "", "C-DX-TRACE")],
        2: [("course.created_at", dt(10), "F-CRS-DEADLINE"), ("course.differential", "", "F-CRS-DIFFERENTIAL")],
        3: [("course.result_value", "99.1", "C-LAB-RESULT_VALUE"), ("lab.recorded_by", "", "F-LAB-RECORDED_BY")],
        4: [("admission.allergy", "", "F-ADM-ALLERGY"), ("discharge.instructions", "", "F-DSC-INSTRUCTIONS")],
        6: [("discharge.diagnosis", "演示归类已调整", "C-DX-CHANGE", "discharge.hospital_course"), ("discharge.clinician", "", "F-DSC-CLINICIAN")],
        7: [("procedure.ended_at", dt(11.5), "C-PRC_ORDER"), ("procedure.complication", "", "F-PRC-COMPLICATION")],
        8: [("meta.ward", "", "F-CASE-WARD"), ("course.allergy", "模拟阳性记录", "C-ADM_CRS_ALLERGY", "admission.allergy")],
        9: [("admission.pressure", "格式演示无分隔符", "F-ADM-PRESSURE_FORMAT"), ("admission.created_at", dt(26), "F-ADM-DEADLINE")],
        10: [("lab.report_at", dt(0.25), "C-LAB_ORDER"), ("lab.specimen", "", "F-LAB-SPECIMEN")],
        12: [("admission.side", opposite, "C-ADM_CRS_SIDE"), ("admission.illness", "", "F-ADM-ILLNESS")],
        13: [("discharge.side", opposite, "C-CRS_DSC_SIDE", "course.side"), ("course.features", "", "F-CRS-FEATURES")],
        14: [("admission.age", 83, "C-AGE", "meta.age"), ("discharge.review_plan", "", "F-DSC-REVIEW_PLAN")],
        15: [("admission.sex", "女" if row["meta"]["sex"] == "男" else "男", "C-SEX", "meta.sex"), ("admission.family", "", "F-ADM-FAMILY")],
        16: [("procedure.consent_at", dt(12.5), "C-CONSENT_ORDER", "procedure.started_at"), ("procedure.clinician", "", "F-PRC-CLINICIAN")],
        18: [("course.result_unit", "另一演示单位", "C-LAB-RESULT_UNIT"), ("admission.personal", "", "F-ADM-PERSONAL")],
        19: [("procedure.planned", "模拟操作 B", "C-PLANNED_PRC"), ("admission.tests", "", "F-ADM-TESTS")],
        20: [("discharge.procedure_performed", "模拟操作 C", "C-PRC_DSC_NAME", "procedure.performed"), ("discharge.hospital_course", "", "F-DSC-HOSPITAL_COURSE")],
        21: [("discharge.actual_discharge", dt(34), "C-DSC_DATETIME", "meta.discharge_at"), ("discharge.status", "", "F-DSC-STATUS")],
        22: [("course.created_at", dt(-1), "C-CRS_EARLY"), ("course.plan", "", "F-CRS-PLAN")],
        24: [("admission.onset_at", dt(0.5), "C-ONSET_ORDER", "meta.admit_at"), ("admission.past", "", "F-ADM-PAST")],
        25: [("procedure", None, "C-PRC-RECORD", "discharge.operation_performed"), ("admission.specialty", "", "F-ADM-SPECIALTY")],
        26: [("admission.created_at", dt(-1), "C-ADM_DONE_EARLY"), ("admission.surgery_history", "", "F-ADM-SURGERY_HISTORY")],
        27: [("discharge.allergy", "模拟补充阳性记录", "C-ADM_DSC_ALLERGY", "admission.allergy"), ("admission.breath", "", "F-ADM-BREATH")],
        28: [("procedure.started_at", dt(-2), "C-PRC_BEFORE_ADM"), ("procedure.consent_at", dt(-3), None), ("admission.physical", "", "F-ADM-PHYSICAL")],
        30: [("meta.discharge_at", dt(12.75), "C-DSC_BEFORE_PRC"), ("discharge.actual_discharge", dt(12.75), None), ("discharge.reason", "", "F-DSC-REASON")],
        31: [("meta.discharge_at", dt(-1), "C-DSC_BEFORE_ADM"), ("discharge.actual_discharge", dt(-1), None), ( "meta.discharge_at", dt(-1), "C-DSC_BEFORE_PRC")],
        32: [("course", None, "F-DOC-CRS")],
    }
    gold = {}
    for path, value, rule_id, *anchor in cases.get(index, []):
        typ, dot, field = path.partition(".")
        if dot:
            target = row["meta"] if typ == "meta" else row["docs"][typ]
            target[field] = value
        else:
            row["docs"].pop(typ)
        if rule_id:
            gold[rule_id] = anchor[0] if anchor else path
    if row["id"] in VALID_CONTROLS:
        assert not gold
        # Executed at exactly the limit, scenario without an operation, and documented change are controls.
        if index == 5:
            row["docs"]["course"]["created_at"] = dt(8)
        elif index == 11:
            row["docs"].pop("procedure")
            row["docs"]["discharge"].update(operation_performed="否", procedure_performed="", procedure_side="")
        elif index == 17:
            row["docs"]["discharge"].update(diagnosis="演示归类已调整", hospital_course="已记录判断变更缘由。")
        elif index == 23:
            row["docs"]["course"]["test"] = "培训检验项 B"
            row["docs"]["course"]["result_value"] = "88"
        elif index == 29:
            row["docs"]["admission"]["created_at"] = dt(24)
    return row, gold


if __name__ == "__main__":
    examples = [fixture(i) for i in range(1, 33)]
    (ROOT / "cases.json").write_text(json.dumps([row for row, _ in examples], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "golden.json").write_text(json.dumps({row["id"]: gold for row, gold in examples}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
