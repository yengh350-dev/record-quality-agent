"""Deterministic paired comparisons of immutable, typed intake reports."""
from collections import Counter, defaultdict

import applicability
import intake

SCHEMA = "record-quality/intake-comparison.v1"
STATES = applicability.STATES
EVALUABLE = {"triggered", "pass"}
SEVERITY = {"high": 0, "medium": 1, "low": 2}
PRIORITY = {
    "masked": 0, "new_trigger": 1, "newly_visible": 2, "rescoped": 3, "coverage_lost": 4,
    "persistent_evidence": 5, "cleared": 6, "state_changed": 7, "evidence_changed": 8, "unchanged": 9,
}


def classify(before, after, changes):
    if before == "triggered":
        if after == "pass":
            return "cleared"
        if after == "unassessable":
            return "masked"
        if after == "not_applicable":
            return "rescoped"
        return "persistent_evidence" if changes else "unchanged"
    if after == "triggered":
        return "new_trigger" if before == "pass" else "newly_visible"
    if before != after:
        return "coverage_lost" if after == "unassessable" else "state_changed"
    return "evidence_changed" if changes else "unchanged"


def paired_sources(before, after):
    if before["key"] == after["key"]:
        raise ValueError("请选择两份不同的归档并指定首测和复测。")
    old, new = before["report"], after["report"]
    if any(report.get("observation_schema") != intake.OBSERVATION_SCHEMA for report in (old, new)):
        raise intake.IntakeConflict("归档缺少完整四态记录。可用原始虚构文件重做预检并保存，再发起对照。")
    for key in ("schema", "input_schema", "connector_version", "rule_version", "rule_digest", "observation_rules"):
        if old.get(key) != new.get(key):
            raise intake.IntakeConflict("两批的规则或接入语义版本不同，请使用同一版本复跑后对照。")
    rules = {rule["id"]: rule for rule in old["observation_rules"]}
    prev = {case["id"]: case for case in old["cases"]}
    curr = {case["id"]: case for case in new["cases"]}
    if (not rules or len(rules) != len(old["observation_rules"]) or
        len(prev) != len(old["cases"]) or len(curr) != len(new["cases"])):
        raise intake.IntakeConflict("归档的病例或规则键缺失或重复。")
    return rules, prev, curr


def source(archive):
    return {"key": archive["key"], "at": archive["at"],
            **{key: archive["report"][key] for key in
               ("report_digest", "input_digest", "rule_digest", "rule_version", "connector_version")}}


def classify_pair(before, after, rule):
    try:
        old, new = before["observations"], after["observations"]
        previous, old_reason, old_required = old["rules"][rule["id"]]
        current, new_reason, new_required = new["rules"][rule["id"]]
        if previous not in STATES or current not in STATES:
            raise ValueError("rule state")
        if old_reason not in applicability.REASONS or new_reason not in applicability.REASONS:
            raise ValueError("rule reason")
        paths = dict.fromkeys([*rule["targets"], *rule["guards"], *old_required, *new_required])
        altered = [path for path in paths if old["anchors"].get(path) != new["anchors"].get(path)]
    except (KeyError, TypeError, ValueError):
        raise intake.IntakeConflict("归档缺少逐项判定与证据。") from None
    changed = bool(altered or (old_reason, old_required) != (new_reason, new_required))
    return {
        "case_id": before["id"], "rule_id": rule["id"], "before": previous, "after": current,
        "kind": classify(previous, current, changed), "evidence_changes": altered,
        "basis_changed": (old_reason, old_required) != (new_reason, new_required),
    }, old_required, new_required, list(paths)


def compare(before, after):
    rules, prev, curr = paired_sources(before, after)
    shared = sorted(prev.keys() & curr.keys())
    added = sorted(curr.keys() - prev.keys())
    removed = sorted(prev.keys() - curr.keys())
    matrix = {row: {col: 0 for col in STATES} for row in STATES}
    kinds = Counter()
    comparative = Counter()
    affected = defaultdict(lambda: {"cells": set(), "high": set(), "cases": set()})
    changed_rows = []
    stable_rows = []
    for case_id in shared:
        first, second = prev[case_id], curr[case_id]
        if any(item["observations"]["rules"].keys() != rules.keys() for item in (first, second)):
            raise intake.IntakeConflict("归档的逐项规则覆盖不完全。")
        for rule in rules.values():
            row, _, new_required, _ = classify_pair(first, second, rule)
            old_state, new_state = row["before"], row["after"]
            kind = row["kind"]
            matrix[old_state][new_state] += 1
            kinds[kind] += 1
            if old_state in EVALUABLE and new_state in EVALUABLE:
                comparative["both_evaluable"] += 1
                comparative["before_triggered"] += old_state == "triggered"
                comparative["after_triggered"] += new_state == "triggered"
            if kind in {"masked", "coverage_lost"}:
                cell = (case_id, rule["id"])
                for path in new_required:
                    entry = affected[path]
                    entry["cells"].add(cell)
                    entry["cases"].add(case_id)
                    if rule["severity"] == "high":
                        entry["high"].add(cell)
            if kind != "unchanged":
                changed_rows.append(row)
            else:
                stable_rows.append([row["case_id"], row["rule_id"], old_state])
    changed_rows.sort(key=lambda row: (SEVERITY[rules[row["rule_id"]]["severity"]], PRIORITY[row["kind"]],
                                       row["case_id"], row["rule_id"]))
    blockers = [{"path": path, "cells": len(items["cells"]), "high": len(items["high"]), "cases": sorted(items["cases"])}
                for path, items in affected.items()]
    blockers.sort(key=lambda row: (-row["high"], -row["cells"], -len(row["cases"]), row["path"]))
    before_counts = Counter({state: sum(matrix[state].values()) for state in STATES})
    after_counts = Counter({state: sum(matrix[row][state] for row in STATES) for state in STATES})
    same = comparative["both_evaluable"]
    report = {
        "schema": SCHEMA, "before": source(before), "after": source(after),
        "observation_schema": intake.OBSERVATION_SCHEMA, "rules": list(rules.values()),
        "cohort": {"paired": shared, "added": added, "removed": removed, "total_cells": len(shared) * len(rules)},
        "matrix": matrix, "counts": {kind: kinds[kind] for kind in PRIORITY},
        "coverage": {"before": applicability.metrics(before_counts), "after": applicability.metrics(after_counts)},
        "both_evaluable": {"denominator": same, "before_triggered": comparative["before_triggered"],
                           "after_triggered": comparative["after_triggered"],
                           "before_rate": comparative["before_triggered"] / same if same else None,
                           "after_rate": comparative["after_triggered"] / same if same else None},
        "rows": changed_rows, "unchanged": stable_rows, "blockers": blockers,
    }
    return {**report, "digest": intake.digest(report)}


def cell(before, after, case_id, rule_id):
    rules, prev, curr = paired_sources(before, after)
    rule = rules[rule_id]
    first, second = prev[case_id], curr[case_id]
    row, old_required, new_required, paths = classify_pair(first, second, rule)
    anchors = []
    for path in paths:
        role = "guard" if path in rule["guards"] else "operand" if path in rule["targets"] else "context"
        anchors.append({"path": path, "role": role,
                        "before": first["observations"]["anchors"].get(path),
                        "after": second["observations"]["anchors"].get(path),
                        "before_blocking": path in old_required, "after_blocking": path in new_required})
    return {
        **row, "rule": rule, "anchors": anchors,
        "before_reason": first["observations"]["rules"][rule_id][1],
        "after_reason": second["observations"]["rules"][rule_id][1],
        "before_case_digest": first["record_digest"], "after_case_digest": second["record_digest"],
    }


def pair_request(conn, query, pinned=False):
    before_key, after_key = query.get("before", ""), query.get("after", "")
    if not before_key or not after_key:
        raise ValueError("请选择首测与复测归档。")
    conn.execute("BEGIN")
    before, after = intake.load(conn, before_key), intake.load(conn, after_key)
    report = compare(before, after)
    if pinned and query.get("digest") != report["digest"]:
        raise intake.IntakeConflict("对照指纹已变化或未提供。请重新打开对照。")
    return before, after, report


def demo(conn, at):
    conn.execute("BEGIN IMMEDIATE")

    def stage(followup):
        payload = {"bundle_json": intake.canonical(intake.example(followup=followup)), "synthetic_only": True}
        checked = intake.preview(payload)
        return intake.save(conn, {**payload, "report_digest": checked["report_digest"]}, at)[0]["key"]

    return {"before": stage(False), "after": stage(True)}
