"""Compare deterministic quality findings for revisions of built-in mock records."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import re

from engine import SEVERITY, analyze_case, evidence, record_digest, value_at
from rules import DOCS, FIELDS, RULES
from training_cases import SCENARIOS, training_case

SCHEMA = "record-quality/recheck.v1"
STATES = ("introduced", "disappeared", "evidence_changed", "persisting")
MAX_EDITS = 40
MAX_FIELD = 1000
DEMO = {
    "admission.chief": "模拟主诉：左侧局部不适，供质控演示。",
    "discharge.procedure_side": "左侧",
    "course.side": "右侧",
    "course.diagnosis": "演示文书归类 · 记录待核对",
}


class RecheckConflict(ValueError):
    pass


def json_text(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(payload):
    return sha256(json_text(payload).encode("utf-8")).hexdigest()


def review(case):
    result = analyze_case(case)
    result.pop("elapsed_ms")
    return result


EDITABLE = {}
for rule in RULES:
    for path in dict.fromkeys([*rule["targets"], *rule["params"].get("match", [])]):
        parent, _, field = path.partition(".")
        if parent == "meta" or not field or field in {"clinician", "recorded_by"}:
            continue
        EDITABLE.setdefault(path, []).append(rule["id"])


def editable_documents(case):
    for doc, label in DOCS.items():
        if doc not in case["docs"]:
            continue
        fields = []
        for path, rules in EDITABLE.items():
            parent, _, key = path.partition(".")
            if parent == doc:
                fields.append({"path": path, "label": FIELDS[key], "value": value_at(case, path), "rules": rules})
        if fields:
            yield {"id": doc, "label": label, "fields": fields}


def workspace(case_id):
    case = training_case(case_id)
    return {
        "baseline": review(case),
        "department": case["meta"]["dept"],
        "training_only": case_id in SCENARIOS,
        "documents": list(editable_documents(case)),
        "demo_edits": DEMO if case_id == "RX-001" else {},
        "max_edits": MAX_EDITS,
        "max_field": MAX_FIELD,
    }


def revise(case, edits, baseline_digest):
    if baseline_digest != record_digest(case):
        raise RecheckConflict("原始样例已更新，请重新载入后再复查。")
    if not isinstance(edits, dict) or not 1 <= len(edits) <= MAX_EDITS:
        raise ValueError(f"请选择并填写 1 至 {MAX_EDITS} 项字段改动。")
    revised = deepcopy(case)
    changes = []
    for path, value in sorted(edits.items()):
        doc, _, key = path.partition(".")
        if path not in EDITABLE or doc not in revised["docs"]:
            raise ValueError("只能修改现有模拟文书中列出的字段。")
        if not isinstance(value, str) or len(value) > MAX_FIELD or any(
            (ord(char) < 32 and char not in "\r\n\t") or 0xD800 <= ord(char) <= 0xDFFF for char in value
        ):
            raise ValueError(f"{DOCS[doc]}的{FIELDS[key]}必须是最多 {MAX_FIELD} 字的文本。")
        previous = value_at(case, path)
        if value == ("" if previous is None else str(previous)):
            continue
        revised["docs"][doc][key] = value
        changes.append({"path": path, "document": DOCS[doc], "field": FIELDS[key], "before": previous, "after": value})
    if not changes:
        raise ValueError("填写的内容与原始样例相同。")
    return revised, changes


def compare(case_id, edits, baseline_digest):
    case = training_case(case_id)
    revised, changes = revise(case, edits, baseline_digest)
    baseline = review(case)
    proposed = review(revised)
    baseline_findings = {row["rule_id"]: row for row in baseline.pop("findings")}
    proposed_findings = {row["rule_id"]: row for row in proposed.pop("findings")}
    deltas = []
    for rule_id in baseline_findings.keys() | proposed_findings.keys():
        before, after = baseline_findings.get(rule_id), proposed_findings.get(rule_id)
        if before is None:
            status = "introduced"
        elif after is None:
            status = "disappeared"
        elif before["evidence"] != after["evidence"]:
            status = "evidence_changed"
        else:
            status = "persisting"
        paths = dict.fromkeys(anchor["path"] for finding in (before, after) if finding for anchor in finding["evidence"])
        anchors = [{"before": evidence(case, path), "after": evidence(revised, path)} for path in paths]
        deltas.append({"rule_id": rule_id, "status": status, "before": before, "after": after, "anchors": anchors})
    deltas.sort(key=lambda row: (STATES.index(row["status"]),
                                SEVERITY[(row["after"] or row["before"])["severity"]], row["rule_id"]))
    counts = Counter(row["status"] for row in deltas)
    return {
        "schema": SCHEMA, "synthetic": True, "case_id": case_id, "rule_version": baseline["rule_version"],
        "department": case["meta"]["dept"], "training_only": case_id in SCENARIOS,
        "baseline": baseline, "proposed": proposed, "edits": changes,
        "counts": {state: counts[state] for state in STATES}, "deltas": deltas,
    }


def ensure_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS recheck_comparisons (
            id INTEGER PRIMARY KEY,
            case_id TEXT NOT NULL,
            at TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            edit_count INTEGER NOT NULL,
            introduced INTEGER NOT NULL,
            disappeared INTEGER NOT NULL,
            payload_digest TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS recheck_case ON recheck_comparisons(case_id, id DESC);
    """)


def save(conn, comparison, expected_digest, at):
    payload_digest = digest(comparison)
    if expected_digest != payload_digest:
        raise RecheckConflict("预览已失效，请重新复查再保存。")
    counts = comparison["counts"]
    conn.execute("""
        INSERT INTO recheck_comparisons(case_id,at,rule_version,edit_count,introduced,disappeared,payload_digest,payload)
        VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(payload_digest) DO NOTHING
    """, (comparison["case_id"], at, comparison["rule_version"], len(comparison["edits"]),
          counts["introduced"], counts["disappeared"], payload_digest, json_text(comparison)))
    row = conn.execute("SELECT * FROM recheck_comparisons WHERE payload_digest = ?", (payload_digest,)).fetchone()
    return packet(row)


def history(conn, case_id, limit, offset):
    conn.execute("BEGIN")
    params = {"case_id": case_id, "limit": limit, "offset": offset}
    predicate = "WHERE (:case_id = '' OR case_id = :case_id)"
    total = conn.execute(f"SELECT COUNT(*) FROM recheck_comparisons {predicate}", params).fetchone()[0]
    rows = conn.execute(f"""
        SELECT 'D-' || id AS key, case_id, at, rule_version, edit_count, introduced, disappeared
        FROM recheck_comparisons {predicate} ORDER BY id DESC LIMIT :limit OFFSET :offset
    """, params)
    return {"comparisons": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}


def packet(row):
    if sha256(row["payload"].encode("utf-8")).hexdigest() != row["payload_digest"]:
        raise RecheckConflict("对照快照指纹不一致，无法打开。")
    return {"key": f"D-{row['id']}", "at": row["at"],
            "payload_digest": row["payload_digest"], "comparison": json.loads(row["payload"])}


def load(conn, key):
    if not re.fullmatch(r"D-[1-9][0-9]{0,17}", key):
        raise KeyError(key)
    row = conn.execute("SELECT * FROM recheck_comparisons WHERE id = ?", (int(key[2:]),)).fetchone()
    if row is None:
        raise KeyError(key)
    return packet(row)
