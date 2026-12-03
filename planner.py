"""Evidence-constrained joint search on the built-in training cases."""
from copy import deepcopy
from functools import lru_cache
from itertools import combinations

from engine import is_blank, normalized, test_condition, value_at
from recheck import EDITABLE, MAX_FIELD, digest, review
from rules import DOCS, FIELDS, RULES
from training_cases import SCENARIOS, training_case

SCHEMA = "record-quality/planner.v1"
MAX_CANDIDATES = 12
MAX_BUDGET = 4
MAX_RESULTS = 6
WEIGHTS = {"high": 9, "medium": 3, "low": 1}

# True allows both hypotheses. False permits the second, direct record as a
# source for the transcribed first field. Every source remains open to review.
COPY_RULES = {
    "C-ADM_CRS_SIDE": True, "C-CRS_DSC_SIDE": True, "C-PRC_DSC_SIDE": False,
    "C-ADM_CRS_ALLERGY": True, "C-ADM_DSC_ALLERGY": True, "C-PRC_DSC_NAME": False,
    "C-LAB-RESULT_VALUE": False, "C-LAB-RESULT_UNIT": False,
}


def graph_dependencies(rule):
    return [*[(path, "operand") for path in rule["targets"]],
            *[(path, "guard") for path in rule["params"].get("match", [])]]


def field_context(case, path):
    document, _, field = path.partition(".")
    return {
        "path": path, "document": DOCS[document], "field": FIELDS[field] if field else DOCS[document],
        "value": value_at(case, path) if field else ("已附" if value_at(case, path) else None),
    }


def sourced_candidates(case, baseline_findings):
    candidates = {}
    for rule in RULES:
        rule_id = rule["id"]
        if rule_id not in COPY_RULES or rule_id not in baseline_findings:
            continue
        # A matching-grade guard (for example the lab item) was already tested
        # by the engine when this rule triggered.
        if rule["op"] != "mismatch" or not test_condition(case, rule):
            continue
        target, source = rule["targets"]
        directions = ((target, source), (source, target)) if COPY_RULES[rule_id] else ((target, source),)
        for target, source in directions:
            before, value = value_at(case, target), value_at(case, source)
            if (target not in EDITABLE or is_blank(before) or is_blank(value) or not isinstance(value, str)
                    or len(value) > MAX_FIELD or normalized(before) == normalized(value)):
                continue
            key = (target, value)
            edit = candidates.setdefault(key, {
                "target": field_context(case, target), "after": value, "sources": [], "rules": [],
            })
            provenance = {**field_context(case, source), "rule_id": rule_id,
                          "guards": [field_context(case, path) for path in rule["params"].get("match", [])]}
            edit["sources"].append(provenance)
            edit["rules"].append(rule_id)
    return sorted(candidates.values(), key=lambda edit: (
        -sum(WEIGHTS[baseline_findings[rule]["severity"]] for rule in edit["rules"]),
        edit["target"]["path"], edit["after"],
    ))


def evidence_graph(case, baseline_findings, candidates):
    edit_paths = {edit["target"]["path"] for edit in candidates}
    nodes, fields, edges = [], {}, []
    for rule in RULES:
        dependencies = graph_dependencies(rule)
        active = rule["id"] in baseline_findings
        if not active and not edit_paths.intersection(path for path, _ in dependencies):
            continue
        nodes.append({
            "id": rule["id"], "title": rule["title"], "op": rule["op"], "severity": rule["severity"],
            "active": active, "weight": WEIGHTS[rule["severity"]], "source": rule["source"],
        })
        for path, role in dependencies:
            fields.setdefault(path, {**field_context(case, path), "editable": path in edit_paths})
            edges.append({"rule": rule["id"], "field": path, "role": role, "weight": WEIGHTS[rule["severity"]]})
    nodes.sort(key=lambda node: (not node["active"], -node["weight"], node["id"]))
    return {"rules": nodes, "fields": list(fields.values()), "edges": edges}


def compare_reviews(baseline, proposed):
    before = {item["rule_id"]: item for item in baseline["findings"]}
    after = {item["rule_id"]: item for item in proposed["findings"]}
    return {
        "introduced": sorted(after.keys() - before.keys()),
        "disappeared": sorted(before.keys() - after.keys()),
        "evidence_changed": sorted(rule for rule in before.keys() & after.keys()
                                   if before[rule]["evidence"] != after[rule]["evidence"]),
    }


def assignment_rank(plan):
    summary = plan["summary"]
    return (summary["high"], summary["total"], len(plan["impact"]["introduced"]), len(plan["edits"]))


def optimize(case, budget=3, locked=()):
    if type(budget) is not int or not 1 <= budget <= MAX_BUDGET:
        raise ValueError(f"试改预算应为 1 至 {MAX_BUDGET} 个字段。")
    if len(locked) > MAX_CANDIDATES or any(path not in EDITABLE for path in locked):
        raise ValueError("锁定字段超出范围或字段不存在。")
    baseline = review(case)
    findings = {item["rule_id"]: item for item in baseline["findings"]}
    pool = sourced_candidates(case, findings)
    locked = set(locked)
    candidates = [edit for edit in pool if edit["target"]["path"] not in locked]
    eligible_count = len(candidates)
    candidates = candidates[:MAX_CANDIDATES]
    graph = evidence_graph(case, findings, pool)

    def replay(indices):
        edits = [candidates[index] for index in indices]
        paths = {edit["target"]["path"] for edit in edits}
        if len(paths) != len(edits):
            return None
        proven = []
        for edit in edits:
            sources = [source for source in edit["sources"] if source["path"] not in paths
                       and not paths.intersection(guard["path"] for guard in source["guards"])]
            if not sources:
                return None
            proven.append({**edit, "sources": sources})
        revised = deepcopy(case)
        for edit in proven:
            doc, field = edit["target"]["path"].split(".")
            revised["docs"][doc][field] = edit["after"]
        result = review(revised) if proven else baseline
        return {"edits": proven, "summary": result["summary"], "impact": compare_reviews(baseline, result),
                "record_digest": result["record_digest"]}

    no_change = replay(())
    full = {(): no_change}
    considered = 0
    for size in range(1, min(budget, len(candidates)) + 1):
        for indices in combinations(range(len(candidates)), size):
            considered += 1
            plan = replay(indices)
            if plan is not None:
                full[indices] = plan
    rank_floor = assignment_rank(no_change)
    improving = sorted((plan for plan in full.values() if assignment_rank(plan) < rank_floor), key=assignment_rank)
    for plan in improving[:MAX_RESULTS]:
        plan["plan_key"] = digest({"schema": SCHEMA, "baseline": baseline["record_digest"],
                                  "rule_version": baseline["rule_version"], "edits": plan["edits"]})[:16]

    greedy_path = ()
    greedy_steps = 0
    for _ in range(budget):
        extensions = [tuple(sorted((*greedy_path, index))) for index in range(len(candidates)) if index not in greedy_path]
        valid = [indices for indices in extensions if indices in full]
        greedy_steps += len(valid)
        if not valid:
            break
        best_next = min(valid, key=lambda indices: assignment_rank(full[indices]))
        if assignment_rank(full[best_next]) >= assignment_rank(full[greedy_path]):
            break
        greedy_path = best_next
    greedy = full[greedy_path]
    exact = improving[0] if improving else no_change
    return {
        "schema": SCHEMA, "synthetic": True, "case_id": case["id"], "department": case["meta"]["dept"],
        "scenario": SCENARIOS.get(case["id"], {}).get("title"),
        "baseline": {key: baseline[key] for key in ("rule_version", "record_digest", "summary")},
        "budget": budget, "locked": sorted(locked), "graph": graph, "plans": improving[:MAX_RESULTS],
        "greedy": {**greedy, "visited_extensions": greedy_steps},
        "joint": {"strict_gain": assignment_rank(exact) < assignment_rank(greedy),
                  "summary": exact["summary"], "edits": len(exact["edits"])},
        "search": {
            "eligible": eligible_count, "candidates": len(candidates), "candidate_cap": MAX_CANDIDATES,
            "considered": considered, "replayed": len(full) - 1, "incompatible": considered - len(full) + 1,
            "improving": len(improving), "complete": eligible_count == len(candidates),
        },
    }


@lru_cache(maxsize=64)
def case_plan(case_id, budget, locked):
    return optimize(training_case(case_id), budget, locked)


def verified_origin(case_id, configuration, edits, expected_record_digest):
    if not isinstance(configuration, dict):
        raise ValueError("推演方案来源格式无效。")
    key, budget, locks = (configuration.get(field) for field in ("key", "budget", "locked"))
    if (not isinstance(key, str) or len(key) != 16 or not isinstance(locks, list)
            or len(locks) > MAX_CANDIDATES or not all(isinstance(path, str) for path in locks)
            or type(budget) is not int or not 1 <= budget <= MAX_BUDGET):
        raise ValueError("推演方案来源格式无效。")
    result = case_plan(case_id, budget, tuple(sorted(set(locks))))
    plan = next((plan for plan in result["plans"] if plan["plan_key"] == key), None)
    if (plan is None or {edit["target"]["path"]: edit["after"] for edit in plan["edits"]} != edits
            or plan["record_digest"] != expected_record_digest):
        raise ValueError("推演方案与副本内容不一致。请重新载入方案或按手工改动提交。")
    return {"schema": SCHEMA, "key": key, "budget": budget, "locked": result["locked"],
            "sources": [{"path": edit["target"]["path"], "from": edit["sources"]} for edit in plan["edits"]]}
