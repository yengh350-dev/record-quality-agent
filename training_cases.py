"""Separate, authored training scenarios for comparative planner tests."""
from copy import deepcopy

from engine import get_case

SCENARIOS = {
    "RX-900": {
        "title": "多文书交叉冲突",
        "purpose": "用最高 4 处字段的预算，观察冲突之间如何争用同一个原文来源。",
        "edits": {
            "admission.side": "右侧",
            "course.side": "双侧",
            "discharge.side": "左侧",
            "admission.allergy": "模拟过敏登记 A",
            "course.allergy": "模拟过敏登记 B",
            "discharge.allergy": "模拟过敏登记 C",
            "course.result_value": "7.2",
            "course.result_unit": "模拟单位 B",
            "discharge.procedure_performed": "模拟操作 B",
        },
    },
    "RX-901": {
        "title": "共享来源冲突",
        "purpose": "用 2 处字段的预算，对照逐步贪心与联合搜索如何处理同一来源。",
        "edits": {
            "admission.chief": "模拟主诉：因局部记录差异进行文书检查。",
            "course.reference": "模拟依据：已核对入院记录第 4 项。",
            "discharge.procedure_side": "左侧",
            "admission.allergy": "模拟过敏登记 A",
            "course.allergy": "模拟过敏登记 B",
            "discharge.allergy": "模拟过敏登记 C",
        },
    },
}


def training_case(case_id):
    if case_id not in SCENARIOS:
        return get_case(case_id)
    scenario = SCENARIOS[case_id]
    case = deepcopy(get_case("RX-001"))
    case.update(id=case_id, label=scenario["title"])
    for path, value in scenario["edits"].items():
        doc, field = path.split(".")
        case["docs"][doc][field] = value
    return case


def catalog():
    return [{"id": case_id, "title": scenario["title"], "purpose": scenario["purpose"]}
            for case_id, scenario in SCENARIOS.items()]
