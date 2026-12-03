"""Typed rule outcomes and reproducible batch views for synthetic records."""
from collections import Counter
from decimal import Decimal, InvalidOperation

from engine import CASES, date, evidence, is_blank, normalized, record_digest, test_condition, value_at
from recheck import DEMO, RecheckConflict, revise, load
from rules import DOCS, RULES, VERSION

SCHEMA = "record-quality/applicability.v1"
STATES = ("triggered", "pass", "unassessable", "not_applicable")
CODES = dict(zip(STATES, "TPUN"))
LABELS = {
    "triggered": "已触发", "pass": "未发现异常", "unassessable": "无法评估", "not_applicable": "不适用",
}
REASONS = {
    "condition_triggered": "已符合该规则的触发条件，需要人工核对。",
    "condition_clear": "所需记录可供判断，本规则在该记录上未触发。",
    "document_unavailable": "依赖文书未附，无法检查其中的字段或比较值。",
    "missing_operand": "至少一处规则取值未填写，不能作出判断。",
    "invalid_datetime": "日期或时间格式无法解析，不能执行时序比较。",
    "invalid_operand": "规则需要可比较的结构化值，原文内容无法作为有效比较值。",
    "guard_missing": "启用比较所需的前提字段未记录。",
    "guard_mismatch": "两处记录明确属于不同检验项目，本比较不适用。",
    "procedure_explicitly_absent": "样例明确登记未操作，且未附操作文书。",
    "operation_not_declared": "规则只检查明确登记已操作的病例。",
    "operation_unknown": "是否已操作未明确登记，无法判断关联文书是否应具备。",
    "no_change": "两处判断记录一致，变更原因规则不适用。",
}
DEMO_BATCH = {
    "RX-001": DEMO,
    "RX-003": {"course.test": "演练检验项 B"},
    "RX-004": {"admission.allergy": CASES["RX-004"]["docs"]["course"]["allergy"]},
}
DATE_OPERATORS = {"earlier", "deadline", "time_mismatch"}
RULE_BY_ID = {rule["id"]: rule for rule in RULES}


def is_age(value):
    try:
        age = Decimal(str(value))
        return age.is_finite() and 0 <= age <= 130 and age == age.to_integral_value()
    except (InvalidOperation, ValueError):
        return False


def classify(case, rule):
    """Each rule has one outcome. Known inputs match the legacy checks."""
    targets, op = rule["targets"], rule["op"]
    if op != "mismatch" and test_condition(case, rule):
        return "triggered", "condition_triggered", ()
    if op == "document":
        return "pass", "condition_clear", ()

    values = [value_at(case, path) for path in targets]
    operation = "discharge.operation_performed"
    if op == "declared_missing":
        declared = values[0]
        if declared == rule["params"]["value"]:
            return "pass", "condition_clear", ()
        if declared == "否":
            return "not_applicable", "operation_not_declared", (targets[0],)
        return "unassessable", "operation_unknown", (targets[0],)

    guards = rule["params"].get("match", [])
    if guards:
        guard_values = [value_at(case, path) for path in guards]
        missing = tuple(path for path, value in zip(guards, guard_values) if is_blank(value))
        if missing:
            return "unassessable", "guard_missing", missing
        if not all(isinstance(value, str) for value in guard_values):
            return "unassessable", "invalid_operand", tuple(guards)
        if normalized(guard_values[0]) != normalized(guard_values[1]):
            return "not_applicable", "guard_mismatch", tuple(guards)

    documents = dict.fromkeys(path.split(".")[0] for path in targets if not path.startswith("meta."))
    absent = tuple(doc for doc in documents if not value_at(case, doc))
    if absent:
        if absent == ("procedure",) and value_at(case, operation) == "否":
            return "not_applicable", "procedure_explicitly_absent", ("procedure", operation)
        return "unassessable", "document_unavailable", absent
    # Conditional rules assess the second operand or the two judgments first.
    if op == "conditional_empty":
        relevant = (1,)
    elif op == "change_unexplained":
        relevant = (0, 1)
    else:
        relevant = range(len(values))
    missing = tuple(targets[index] for index in relevant if is_blank(values[index]))
    if missing:
        return "unassessable", "missing_operand", missing
    if op in DATE_OPERATORS:
        invalid = tuple(path for path, value in zip(targets, values) if date(value) is None)
        if invalid:
            return "unassessable", "invalid_datetime", invalid
    if op == "mismatch":
        invalid = tuple(path for path, value in zip(targets, values)
                        if not isinstance(value, (str, int, float)) or isinstance(value, bool)
                        or (path.endswith(".age") and not is_age(value)))
        if invalid:
            return "unassessable", "invalid_operand", invalid
        if test_condition(case, rule):
            return "triggered", "condition_triggered", ()
    if op == "change_unexplained" and normalized(values[0]) == normalized(values[1]):
        return "not_applicable", "no_change", tuple(targets[:2])
    return "pass", "condition_clear", ()


def details(case, rule):
    state, reason, blocking = classify(case, rule)
    guards = rule["params"].get("match", [])
    paths = dict.fromkeys([*blocking, *rule["targets"], *guards])
    fields = []
    for path in paths:
        if "." in path:
            anchor = evidence(case, path)
        else:
            missing = not value_at(case, path)
            anchor = {"path": path, "document_id": path, "document": DOCS[path], "field_id": "",
                      "field": "文书状态", "excerpt": "未发现该文书" if missing else "已附文书",
                      "missing": missing, "start": None, "end": None}
        fields.append({**anchor, "blocking": path in blocking,
                       "role": "guard" if path in guards else "operand" if path in rule["targets"] else "context"})
    return {"state": state, "reason": reason, "why": REASONS[reason], "fields": fields}


def cohort(department="", ids=""):
    if department and department not in {case["meta"]["dept"] for case in CASES.values()}:
        raise ValueError("科室筛选无效。")
    requested = list(dict.fromkeys(ids.upper().split(","))) if ids else list(CASES)
    if len(requested) > len(CASES) or any(case_id not in CASES for case_id in requested):
        raise ValueError("批量分析只接受登记的原始模拟病例编号。")
    return [CASES[case_id] for case_id in requested if not department or CASES[case_id]["meta"]["dept"] == department]


def rule_scope(layer="", query=""):
    if layer not in ("", "form", "content") or len(query) > 120:
        raise ValueError("规则筛选无效。")
    needle = normalized(query)
    return [rule for rule in RULES if (not layer or rule["layer"] == layer)
            and (not needle or needle in normalized(rule["id"] + " " + rule["title"]))]


def replay_source(case, archive=None):
    case_id = case["id"]
    if archive is None:
        edits = DEMO_BATCH[case_id]
        revised, _ = revise(case, edits, record_digest(case))
        return revised, {"source": "demo", "rule_version": VERSION}
    comparison = archive["comparison"]
    if comparison["case_id"] != case_id or comparison.get("synthetic") is not True:
        raise RecheckConflict("复查档案与批量病例不一致。")
    edits = {item["path"]: item["after"] for item in comparison["edits"]}
    revised, _ = revise(case, edits, comparison["baseline"]["record_digest"])
    if record_digest(revised) != comparison["proposed"]["record_digest"]:
        raise RecheckConflict("复查档案中的副本指纹已变化，无法重跑该批次。")
    return revised, {"source": archive["key"], "rule_version": comparison["rule_version"],
                     "archive_digest": archive["payload_digest"]}


def overlays_for(cases, preview_demo, archive_keys, conn):
    if (preview_demo and archive_keys) or len(archive_keys) > len(CASES) or len(archive_keys) != len(set(archive_keys)):
        raise ValueError("请选择一组无重复的复查档案，或单独使用内置演练。")
    known = {case["id"]: case for case in cases}
    if preview_demo:
        return {case_id: replay_source(case) for case_id, case in known.items() if case_id in DEMO_BATCH}
    overlays = {}
    for key in archive_keys:
        archive = load(conn, key)
        case_id = archive["comparison"]["case_id"]
        if case_id not in known:
            raise ValueError(f"复查档案 {key} 所属病例不在本次筛选范围。")
        if case_id in overlays:
            raise ValueError(f"每个病例可选择一份复查档案，{case_id} 重复。")
        overlays[case_id] = replay_source(known[case_id], archive)
    return overlays


def metrics(counts):
    all_counts = {state: counts[state] for state in STATES}
    evaluable = counts["triggered"] + counts["pass"]
    eligible = evaluable + counts["unassessable"]
    return {**all_counts, "total": sum(all_counts.values()), "evaluable": evaluable, "eligible": eligible,
            "coverage": evaluable / eligible if eligible else None,
            "trigger_rate": counts["triggered"] / evaluable if evaluable else None}


def matrix(cases, rules, overlays):
    cells = []
    initial, final, paired_before, paired_after, reasons = (Counter() for _ in range(5))
    transitions = Counter()
    for case in cases:
        case_id = case["id"]
        original = [classify(case, rule) for rule in rules]
        revised, origin = overlays.get(case_id, (None, None))
        proposed = [classify(revised, rule) for rule in rules] if revised else original
        initial.update(record[0] for record in original)
        final.update(record[0] for record in proposed)
        reasons.update(reason for state, reason, _ in proposed if state in {"unassessable", "not_applicable"})
        row = {
            "case_id": case_id, "department": case["meta"]["dept"], "record_digest": record_digest(case),
            "before": "".join(CODES[record[0]] for record in original),
        }
        if revised:
            paired_before.update(record[0] for record in original)
            paired_after.update(record[0] for record in proposed)
            transitions.update((before[0], after[0]) for before, after in zip(original, proposed))
            row.update(after="".join(CODES[record[0]] for record in proposed), origin=origin,
                       revised_digest=record_digest(revised))
        cells.append(row)
    packet = {
        "schema": SCHEMA, "rule_version": VERSION, "synthetic": True,
        "rules": [{key: rule[key] for key in ("id", "layer", "title", "severity")} for rule in rules],
        "cells": cells, "codes": CODES,
        "summary": {"baseline": metrics(initial), "effective": metrics(final), "paired_cases": len(overlays),
                    "paired_baseline": metrics(paired_before), "paired_result": metrics(paired_after),
                    "changed": sum(value for (before, after), value in transitions.items() if before != after),
                    "transitions": [{"before": before, "after": after, "total": value}
                                    for (before, after), value in sorted(transitions.items())],
                    "reasons": [{"code": reason, "label": REASONS[reason], "total": count}
                                for reason, count in sorted(reasons.items(), key=lambda item: (-item[1], item[0]))]},
    }
    return packet


def csv_matrix(report, state="", changes_only=False):
    if state and state not in STATES:
        raise ValueError("规则状态筛选无效。")
    state_code = CODES.get(state)
    labels = {code: LABELS[value] for value, code in CODES.items()}
    yield ["病例", "科室", "规则", "规则名称", "原始状态", "复查状态", "复查来源", "复算规则版本",
           "档案原始规则版本", "原始记录指纹", "副本记录指纹", "矩阵口径"]
    for row in report["cells"]:
        for index, rule in enumerate(report["rules"]):
            before, after = row["before"][index], row.get("after", row["before"])[index]
            if (state_code and state_code != after) or (changes_only and after == before):
                continue
            origin = row.get("origin", {})
            yield [row["case_id"], row["department"], rule["id"], rule["title"], labels[before],
                   labels[after] if origin else "", origin.get("source", ""), report["rule_version"],
                   origin.get("rule_version", ""), row["record_digest"], row.get("revised_digest", ""),
                   report["schema"]]
