"""Release experiments over immutable synthetic oracle fixtures."""
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import json
import re

from applicability import classify, details
from engine import CASES, ROOT, get_case, record_digest
from recheck import digest, json_text, RecheckConflict
from rules import RULES, VERSION

SCHEMA = "record-quality/release-gate.v1"
ORACLE = {
    "cases.json": "29f3213fa5e5c0ebcdaebcb18afc60ca62cc38942f655b9c092571c54d66226a",
    "golden.json": "d4be245af9e9050dadc4e264ab0d805cb53f98827d0d898e3f16d5c96ea9ef94",
    "release-gate-boundaries.json": "813a64c865102ab9d6c8c9e6f6ed76887235595d65152336f22a2d81bf44ad9f",
}
RULES_BY_ID = {rule["id"]: rule for rule in RULES}
ENABLED = "enabled"
SETTINGS = {
    "course_hours": {"id": "F-CRS-DEADLINE", "type": "integer", "default": RULES_BY_ID["F-CRS-DEADLINE"]["params"]["hours"], "min": 1, "max": 48,
                     "label": "首次病程完成时限"},
    "admission_hours": {"id": "F-ADM-DEADLINE", "type": "integer", "default": RULES_BY_ID["F-ADM-DEADLINE"]["params"]["hours"], "min": 1, "max": 72,
                        "label": "入院记录完成时限"},
    "same_lab_test": {"id": "C-LAB-RESULT_VALUE", "type": "boolean", "default": True,
                      "label": "数值比较限制为同一检验项目"},
    "trace_check": {"id": "C-DX-TRACE", "type": "boolean", "default": True,
                    "label": "检查首次病程判断依据"},
}
PRESETS = {
    "baseline": {"label": "基线对照", "config": {key: setting["default"] for key, setting in SETTINGS.items()}},
    "pressure": {"label": "压力演练", "config": {"course_hours": 12, "admission_hours": 16,
                                               "same_lab_test": False, "trace_check": False}},
}
MAX_COVER_OBLIGATIONS = 18
MAX_COVER_WORK = 65_536
RISK = {"high": 0, "medium": 1, "low": 2}


def checked_config(config):
    if not isinstance(config, dict) or set(config) != set(SETTINGS):
        raise ValueError("请为试验规则包提供全部已登记参数。")
    for key, spec in SETTINGS.items():
        value = config[key]
        if spec["type"] == "integer":
            if type(value) is not int or not spec["min"] <= value <= spec["max"]:
                raise ValueError(f"{spec['label']}应在 {spec['min']}–{spec['max']} 小时。")
        elif type(value) is not bool:
            raise ValueError(f"{spec['label']}的开关格式无效。")
    return {key: config[key] for key in SETTINGS}


def checked_oracle():
    contents = {}
    for name, expected in ORACLE.items():
        try:
            raw = (ROOT / "data" / name).read_bytes()
        except FileNotFoundError as error:
            raise RecheckConflict("缺少锁定的合成样本或标注，当前发布验证无法继续。") from error
        if sha256(raw).hexdigest() != expected:
            raise RecheckConflict("锁定的合成样本或标注发生变化，当前发布验证无法继续。")
        contents[name] = raw
    return contents


@lru_cache(maxsize=1)
def reference_fixtures():
    sources = checked_oracle()
    golden = json.loads(sources["golden.json"])
    if set(CASES) != set(golden):
        raise RecheckConflict("原始病例集与锁定标注编号不一致。")
    if any(not rule_ids.keys() <= RULES_BY_ID.keys() for rule_ids in golden.values()):
        raise RecheckConflict("正式规则包缺少锁定标注中的规则，当前发布验证无法继续。")
    yield_cases = [(get_case(case_id), "锁定合成病例", {
        rule["id"]: ("triggered", expected[rule["id"]]) if rule["id"] in expected else ("not_triggered", None)
        for rule in RULES}) for case_id, expected in golden.items()]
    boundaries = json.loads(sources["release-gate-boundaries.json"])
    base = get_case(boundaries["base_case_id"])
    for probe in boundaries["probes"]:
        case = deepcopy(base)
        case.update(id=probe["id"], label=probe["title"])
        for path, value in probe["patch"].items():
            doc, separator, field = path.partition(".")
            if separator:
                (case["meta"] if doc == "meta" else case["docs"][doc])[field] = value
            else:
                case["docs"].pop(doc)
        yield_cases.append((case, "作者标注边界", {rule_id: (state, None) for rule_id, state in probe["expected"].items()}))
    return tuple(yield_cases)


def pack(config):
    candidate = deepcopy(RULES_BY_ID)
    candidate["F-CRS-DEADLINE"]["params"]["hours"] = config["course_hours"]
    candidate["F-ADM-DEADLINE"]["params"]["hours"] = config["admission_hours"]
    if not config["same_lab_test"]:
        candidate["C-LAB-RESULT_VALUE"]["params"].pop("match", None)
    if not config["trace_check"]:
        candidate["C-DX-TRACE"][ENABLED] = False
    return candidate


def measured(case, rule):
    if rule.get(ENABLED) is False:
        return ("disabled", "experiment_disabled", (), None)
    state, reason, blockers = classify(case, rule)
    primary = None
    if state == "triggered":
        primary = rule["targets"][2 if rule["op"] == "change_unexplained" else 0]
    return state, reason, blockers, primary


def exposed_evidence(case, rule):
    if rule.get(ENABLED) is False:
        return {"state": "disabled", "reason": "experiment_disabled", "why": "试验包未启用此规则。", "fields": []}
    return details(case, rule)


def issue(expected, anchor, observed):
    state, _, _, primary = observed
    if expected == "triggered":
        if state != "triggered":
            return "false_negative"
        if anchor and anchor != primary:
            return "anchor_shift"
    elif state == "triggered":
        return "false_positive"
    elif expected != "not_triggered" and expected != state:
        return "state_mismatch"
    return None


def counts_for(counter):
    tp, fp, fn = (counter[key] for key in ("tp", "fp", "fn"))
    return {**{key: counter[key] for key in ("tp", "fp", "fn", "tn", "anchor_shift", "state_mismatch")},
            "positive_denominator": tp + fn,
            "alert_denominator": tp + fp,
            "recall": tp / (tp + fn) if tp + fn else None,
            "false_discovery": fp / (tp + fp) if tp + fp else None}


def witness_set(support, obligation_limit=MAX_COVER_OBLIGATIONS, work_limit=MAX_COVER_WORK):
    """Find a minimum-cardinality cover, using stable case IDs to break ties."""
    universe = sorted(set().union(*support.values())) if support else []
    if not universe:
        return {"cases": [], "obligations": [], "tested_states": 0, "exact": True}
    bits = {item: 1 << index for index, item in enumerate(universe)}
    masks = [(case_id, sum(bits[value] for value in values))
             for case_id, values in sorted(support.items()) if values]
    full_mask = (1 << len(bits)) - 1
    solutions = {0: ()}
    visited = 0
    exact = len(universe) <= obligation_limit
    if exact:
        for case_id, mask in masks:
            for seen, path in list(solutions.items()):
                if visited >= work_limit:
                    exact = False
                    break
                visited += 1
                new_mask = seen | mask
                proposed = (*path, case_id)
                current = solutions.get(new_mask)
                if current is None or (len(proposed), proposed) < (len(current), current):
                    solutions[new_mask] = proposed
            if not exact:
                break
    if exact:
        chosen = solutions[full_mask]
    else:
        remaining, path = set(universe), []
        while remaining:
            case_id = min(support, key=lambda case: (-len(support[case] & remaining), case))
            path.append(case_id)
            remaining.difference_update(support[case_id])
        chosen = tuple(sorted(path))
    covered = set().union(*(support[case_id] for case_id in chosen))
    if covered != set(universe):
        raise RuntimeError("Witness cover failed verification")
    return {"cases": [{"id": case_id, "obligations": sorted(support[case_id])} for case_id in chosen],
            "obligations": universe, "tested_states": visited, "exact": exact}


def compare(config):
    config = checked_config(config)
    # Byte-level check on every trial. Cached parsed fixtures stay immutable.
    checked_oracle()
    active, draft = RULES_BY_ID, pack(config)
    metrics = {side: defaultdict(Counter) for side in ("baseline", "candidate")}
    gate = Counter()
    changes, signatures = [], defaultdict(set)
    cases, labels = Counter(), Counter()
    for case, kind, expected_rules in reference_fixtures():
        cases[kind] += 1
        fingerprint = record_digest(case)
        for rule_id, (expected, anchor) in expected_rules.items():
            labels[kind] += 1
            before, after = measured(case, active[rule_id]), measured(case, draft[rule_id])
            issues = (issue(expected, anchor, before), issue(expected, anchor, after))
            risk = active[rule_id]["severity"]
            for side, observation, finding in zip(("baseline", "candidate"), (before, after), issues):
                observed = observation[0]
                kind_of = "tp" if observed == expected == "triggered" else (
                    "fp" if observed == "triggered" else "fn" if expected == "triggered" else "tn")
                for group in ("all", risk):
                    metrics[side][group][kind_of] += 1
                    if finding in ("anchor_shift", "state_mismatch"):
                        metrics[side][group][finding] += 1
            if issues[1]:
                gate[issues[1]] += 1
                if issues[1] == "false_negative" and risk == "high":
                    gate["high_false_negative"] += 1
            before_paths = (*active[rule_id]["targets"], *active[rule_id]["params"].get("match", []))
            after_paths = (*draft[rule_id]["targets"], *draft[rule_id]["params"].get("match", []))
            changed = before != after or before_paths != after_paths
            if not changed and not issues[1]:
                continue
            status = issues[1] or "observed_change"
            signature = f"{rule_id}/{before[0]}/{after[0]}/{status}"
            signatures[case["id"]].add(signature)
            changes.append({"case_id": case["id"], "case_label": case["label"], "suite": kind,
                            "case_digest": fingerprint, "rule_id": rule_id, "title": active[rule_id]["title"],
                            "risk": risk, "expected": expected, "expected_anchor": anchor, "issue": status,
                            "baseline_issue": issues[0], "signature": signature,
                            "before": exposed_evidence(case, active[rule_id]), "after": exposed_evidence(case, draft[rule_id])})
    changes.sort(key=lambda row: (row["issue"] == "observed_change", RISK[row["risk"]], row["rule_id"], row["case_id"]))
    witnesses = witness_set(signatures)
    reasons = ("false_negative", "false_positive", "state_mismatch", "anchor_shift", "high_false_negative")
    verdict = "blocked" if any(gate[key] for key in reasons) else "passed"
    return {
        "schema": SCHEMA, "synthetic": True, "rule_version": VERSION, "config": config,
        "base_pack_digest": digest(active), "candidate_pack_digest": digest(draft), "oracle": ORACLE,
        "suites": [{"name": name, "cases": count, "labels": labels[name]} for name, count in cases.items()],
        "verdict": verdict, "gate": {key: gate[key] for key in reasons},
        "metrics": {side: {key: counts_for(bucket.get(key, Counter())) for key in ("all", *RISK)}
                    for side, bucket in metrics.items()},
        "material_changes": sum(row["issue"] == "observed_change" for row in changes),
        "changes": changes, "witnesses": witnesses,
    }


def ensure_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS release_gate_reports(
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            verdict TEXT NOT NULL,
            report_digest TEXT NOT NULL UNIQUE,
            report_json TEXT NOT NULL
        );
    """)


def rows(conn):
    return [{"key": f"G-{item['id']}", "at": item["at"], "verdict": item["verdict"]}
            for item in conn.execute("SELECT id, at, verdict FROM release_gate_reports ORDER BY id DESC LIMIT 20")]


def packet(row):
    if sha256(row["report_json"].encode("utf-8")).hexdigest() != row["report_digest"]:
        raise RecheckConflict("门禁报告指纹不一致，无法读取。")
    return {"key": f"G-{row['id']}", "at": row["at"], "report_digest": row["report_digest"],
            "report": json.loads(row["report_json"])}


def save(conn, report, expected_digest, at):
    checksum = digest(report)
    if expected_digest != checksum:
        raise RecheckConflict("试验参数或基准已变化，请重新运行门禁。")
    conn.execute("""
        INSERT INTO release_gate_reports(at,verdict,report_digest,report_json)
        VALUES(?,?,?,?) ON CONFLICT(report_digest) DO NOTHING
    """, (at, report["verdict"], checksum, json_text(report)))
    return packet(conn.execute("SELECT * FROM release_gate_reports WHERE report_digest=?", (checksum,)).fetchone())


def load(conn, key):
    if not re.fullmatch(r"G-[1-9][0-9]{0,17}", key):
        raise KeyError(key)
    row = conn.execute("SELECT * FROM release_gate_reports WHERE id=?", (int(key[2:]),)).fetchone()
    if row is None:
        raise KeyError(key)
    return packet(row)


def replay(frozen):
    candidate = compare(frozen["report"]["config"])
    checksum = digest(candidate)
    return {"key": frozen["key"], "matches": checksum == frozen["report_digest"],
            "archived_digest": frozen["report_digest"], "recomputed_digest": checksum,
            "matched_witness_cases": len(candidate["witnesses"]["cases"]) if checksum == frozen["report_digest"] else 0}
