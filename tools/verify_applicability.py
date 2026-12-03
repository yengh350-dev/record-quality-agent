"""Adversarial applicability tests against the synthetic clinical rule engine."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from applicability import classify
from engine import CASES, analyze_case
from rules import RULES

RULE = {rule["id"]: rule for rule in RULES}


def changed(base, updates):
    case = deepcopy(CASES[base])
    for path, value in updates.items():
        doc, field = path.split(".", 1)
        section = case["meta"] if doc == "meta" else case["docs"][doc]
        section[field] = value
    return case


def expect(case, rule_id, status, blocking=None):
    actual, reason, paths = classify(case, RULE[rule_id])
    assert actual == status, (case["id"], rule_id, status, actual, reason, paths)
    if blocking:
        assert blocking in paths, (rule_id, paths)
    return reason, paths


def edge_cases():
    # One rule, three materially different reasons for no observed mismatch.
    lab = "C-LAB-RESULT_VALUE"
    original = CASES["RX-003"]
    expect(original, lab, "triggered")
    matching = changed("RX-003", {"course.result_value": original["docs"]["lab"]["result_value"]})
    expect(matching, lab, "pass")
    expect(changed("RX-003", {"course.test": "另一模拟检验项目"}), lab, "not_applicable")
    expect(changed("RX-003", {"course.test": " \t "}), lab, "unassessable", "course.test")
    expect(changed("RX-003", {"course.result_value": None}), lab, "unassessable", "course.result_value")

    missing_side = changed("RX-001", {"discharge.procedure_side": ""})
    expect(missing_side, "C-PRC_DSC_SIDE", "unassessable", "discharge.procedure_side")
    copied_side = changed("RX-001", {"discharge.procedure_side": "左侧"})
    expect(copied_side, "C-PRC_DSC_SIDE", "pass")
    malformed_date = changed("RX-002", {"course.created_at": "2026-13-01 01:00"})
    expect(malformed_date, "F-CRS-CREATED_AT_FORMAT", "triggered")
    expect(malformed_date, "F-CRS-DEADLINE", "unassessable", "course.created_at")

    valid_boundary = changed("RX-002", {"meta.admit_at": "2026-11-26T08:00",
                                        "course.created_at": "2026-11-26T16:00:00.000000"})
    outside_boundary = changed("RX-002", {"meta.admit_at": "2026-11-26T08:00",
                                          "course.created_at": "2026-11-26T16:00:00.000001"})
    expect(valid_boundary, "F-CRS-DEADLINE", "pass")
    expect(outside_boundary, "F-CRS-DEADLINE", "triggered")

    expect(CASES["RX-032"], "F-DOC-CRS", "triggered")
    expect(CASES["RX-032"], "F-CRS-FEATURES", "unassessable", "course")
    expect(changed("RX-001", {"course.features": ""}), "F-CRS-FEATURES", "triggered")
    expect(CASES["RX-025"], "C-PRC-RECORD", "triggered")
    expect(changed("RX-001", {"admission.age": "未记录的年龄"}), "C-AGE", "unassessable", "admission.age")
    expect(changed("RX-003", {"course.test": 3, "lab.test": 3}), lab, "unassessable", "course.test")


def corpus_partition():
    metrics = Counter()
    disagreements = []
    for case_id, case in CASES.items():
        legacy = {result["rule_id"] for result in analyze_case(case)["findings"]}
        for rule in RULES:
            state, reason, paths = classify(case, rule)
            metrics[state] += 1
            if (state == "triggered") != (rule["id"] in legacy):
                disagreements.append((case_id, rule["id"], state, reason, paths))
    assert not disagreements, disagreements[:10]
    assert sum(metrics.values()) == len(CASES) * len(RULES)
    assert metrics == {"triggered": 54, "pass": 2993, "unassessable": 36, "not_applicable": 53}
    return metrics


if __name__ == "__main__":
    edge_cases()
    print(f"Boundary fixtures and {len(CASES) * len(RULES)} rule/case cells passed. Corpus counts: {dict(corpus_partition())}")
