"""Independent, blinded review of paired synthetic record-rule evidence."""
from hashlib import sha256
import json
import re
from secrets import token_urlsafe

import intake
import intake_compare

SCHEMA = "record-quality/adjudicated-reference.v1"
LABELS = {
    "supports": "证据支持",
    "needs_evidence": "仍需补证",
    "dispute": "判定存疑",
    "uncertain": "暂不判断",
}
ROLES = ("a", "b", "lead")
MAX_ITEMS = 12
MIN_KAPPA_ITEMS = 5
TOKEN = re.compile(r"ADJ-[A-Za-z0-9_-]{32}")
DEMO_LABELS = {
    "a": ("supports", "dispute", "supports", "needs_evidence", "uncertain", "supports", "uncertain"),
    "b": ("supports", "needs_evidence", "supports", "needs_evidence", "dispute", "supports", "needs_evidence"),
    "lead": ("supports", "needs_evidence", "supports", "needs_evidence", "uncertain", "supports", "needs_evidence"),
}
DEMO_REASONS = {
    "supports": "取值与前提足以支持演练中的规则判定。",
    "needs_evidence": "重新核对缺失字段或比较前提后再判断。",
    "dispute": "结合两份文书复核此项判定及其依据。",
    "uncertain": "当前演练材料不足以独立确认。",
}


class SeatDenied(ValueError):
    pass


def ensure_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS adjudication_sessions (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            snapshot TEXT NOT NULL,
            snapshot_digest TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS adjudication_seats (
            token_hash TEXT PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES adjudication_sessions(id),
            role TEXT NOT NULL CHECK(role IN ('a','b','lead')),
            UNIQUE(session_id, role)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS adjudication_ballots (
            session_id INTEGER NOT NULL REFERENCES adjudication_sessions(id),
            role TEXT NOT NULL CHECK(role IN ('a','b','lead')),
            at TEXT NOT NULL,
            vote_digest TEXT NOT NULL,
            votes TEXT NOT NULL,
            PRIMARY KEY(session_id, role)
        )
    """)


def token_hash(token):
    return sha256(token.encode("ascii")).hexdigest()


def session_key(ident):
    return f"J-{ident}"


def open_pair(conn, before, after, expected):
    if not isinstance(before, str) or not isinstance(after, str) or not before or not after:
        raise ValueError("请选择首测与复测归档。")
    first, second = intake.load(conn, before), intake.load(conn, after)
    report = intake_compare.compare(first, second)
    if expected != report["digest"]:
        raise intake.IntakeConflict("对照已变化，请重新选择证据。")
    return first, second, report


def selected_pairs(report, selected):
    if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_ITEMS:
        raise ValueError(f"请选择 1–{MAX_ITEMS} 个发生变化的配对项。")
    if any(not isinstance(row, dict) or set(row) != {"case_id", "rule_id"} or
           not all(isinstance(value, str) for value in row.values()) for row in selected):
        raise ValueError("复测配对项需要病例编号和规则编号。")
    ids = {(row["case_id"], row["rule_id"]) for row in selected}
    choices = [(row["case_id"], row["rule_id"]) for row in report["rows"]
               if (row["case_id"], row["rule_id"]) in ids]
    if len(ids) != len(selected) or len(choices) != len(selected):
        raise ValueError("所选配对项重复或不在当前变化队列中。")
    return choices


def create(conn, before, after, report, selected, at, example=False):
    choices = selected_pairs(report, selected)
    items = [{"id": f"E-{index}", **intake_compare.cell(before, after, case_id, rule_id)}
             for index, (case_id, rule_id) in enumerate(choices, 1)]
    snapshot = {
        "schema": SCHEMA, "before": report["before"], "after": report["after"],
        "comparison_digest": report["digest"], "observation_schema": report["observation_schema"],
        "demo": example, "items": items,
    }
    row = conn.execute("INSERT INTO adjudication_sessions (at,snapshot,snapshot_digest) VALUES (?,?,?)",
                       (at, intake.canonical(snapshot), intake.digest(snapshot)))
    ident = row.lastrowid
    tokens = {role: f"ADJ-{token_urlsafe(24)}" for role in ROLES}
    conn.executemany("INSERT INTO adjudication_seats (token_hash,session_id,role) VALUES (?,?,?)",
                     [(token_hash(token), ident, role) for role, token in tokens.items()])
    return {"key": session_key(ident), "tokens": tokens}


def create_from_request(conn, payload, at):
    conn.execute("BEGIN IMMEDIATE")
    first, second, report = open_pair(conn, payload.get("before"), payload.get("after"), payload.get("digest"))
    return create(conn, first, second, report, payload.get("selected"), at)


def demo(conn, at):
    keys = intake_compare.demo(conn, at)
    first, second = intake.load(conn, keys["before"]), intake.load(conn, keys["after"])
    report = intake_compare.compare(first, second)
    selected = [{key: row[key] for key in ("case_id", "rule_id")} for row in report["rows"]]
    return create(conn, first, second, report, selected, at, example=True)


def identity(conn, token):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise SeatDenied("席位码无效，请核对后重试。")
    result = conn.execute("""
        SELECT s.id, s.at, s.snapshot, s.snapshot_digest, t.role
        FROM adjudication_seats t JOIN adjudication_sessions s ON s.id=t.session_id
        WHERE t.token_hash=?
    """, (token_hash(token),)).fetchone()
    if result is None:
        raise SeatDenied("席位码无效，请核对后重试。")
    snapshot = json.loads(result["snapshot"])
    if intake.digest(snapshot) != result["snapshot_digest"]:
        raise intake.IntakeConflict("证据包的冻结指纹不匹配。")
    return result, snapshot


def ballot(conn, ident, role):
    stored = conn.execute("SELECT at, votes, vote_digest FROM adjudication_ballots WHERE session_id=? AND role=?",
                          (ident, role)).fetchone()
    if stored is None:
        return None
    votes = json.loads(stored["votes"])
    if intake.digest(votes) != stored["vote_digest"]:
        raise intake.IntakeConflict("已保存意见的指纹不匹配。")
    return {"at": stored["at"], "digest": stored["vote_digest"], "votes": votes}


def agreement(first, second):
    keys = tuple(LABELS)
    matrix = {first: {second: 0 for second in keys} for first in keys}
    other = {item["id"]: item["label"] for item in second}
    rated = 0
    unresolved = 0
    for item in first:
        if item["id"] not in other:
            continue
        a, b = item["label"], other[item["id"]]
        matrix[a][b] += 1
        rated += 1
        unresolved += "uncertain" in (a, b)
    same = sum(matrix[label][label] for label in keys)
    expected_count = sum(sum(matrix[label].values()) * sum(matrix[a][label] for a in keys) for label in keys)
    denominator = rated * rated - expected_count
    reason = "insufficient" if rated < MIN_KAPPA_ITEMS else "degenerate" if denominator == 0 else None
    return {
        "matrix": matrix, "paired": rated, "matches": same, "disagreements": rated - same,
        "uncertain_pairs": unresolved, "observed": same / rated if rated else None,
        "expected": expected_count / (rated * rated) if rated else None,
        "kappa": None if reason else (same * rated - expected_count) / denominator,
        "kappa_reason": reason, "minimum_items": MIN_KAPPA_ITEMS,
    }


def result_view(conn, row, snapshot):
    ident, role = row["id"], row["role"]
    own = ballot(conn, ident, role)
    common = {
        "key": session_key(ident), "at": row["at"], "role": role, "revision": 2 if own else 1,
        "snapshot_digest": row["snapshot_digest"], "snapshot": snapshot,
        "own": own, "labels": LABELS,
        "state": "submitted" if own else "review",
    }
    if role == "lead":
        first, second = (ballot(conn, ident, reviewer) for reviewer in ("a", "b"))
        if not first or not second:
            return {**common, "state": "waiting"}
        metrics = agreement(first["votes"], second["votes"])
        reference = None if not own else {label: sum(vote["label"] == label for vote in own["votes"]) for label in LABELS}
        return {**common, "state": "sealed" if own else "adjudicate", "agreement": metrics,
                "reviewers": {"a":first, "b":second}, "reference_counts": reference,
                "teaching": practice(snapshot, role) if not own else None}
    return {**common, "teaching": practice(snapshot, role) if not own else None}


def practice(snapshot, role):
    if not snapshot["demo"]:
        return None
    return [{"id": item["id"], "label": label, "note": DEMO_REASONS[label]}
            for item, label in zip(snapshot["items"], DEMO_LABELS[role])]


def read(conn, token):
    conn.execute("BEGIN")
    row, snapshot = identity(conn, token)
    return result_view(conn, row, snapshot)


def normalized_votes(raw, items, lead):
    if not isinstance(raw, list) or len(raw) != len(items):
        raise ValueError("请逐项填写意见后提交整批。")
    valid_ids = {item["id"] for item in items}
    votes = {}
    for vote in raw:
        if not isinstance(vote, dict) or set(vote) != {"id", "label", "note"}:
            raise ValueError("每项意见需要编号、标签和理由。")
        ident, label, note = vote["id"], vote["label"], vote["note"]
        if not isinstance(ident, str) or ident not in valid_ids or ident in votes:
            raise ValueError("意见编号无效或重复。")
        if not isinstance(label, str) or label not in LABELS:
            raise ValueError("意见标签无效。")
        if not isinstance(note, str) or len(note) > 240 or any(not ch.isprintable() and ch != "\n" for ch in note):
            raise ValueError("理由最多 240 个可见字符。")
        note = note.strip()
        if not note and (lead or label != "supports"):
            raise ValueError("请为需复核的意见或仲裁结论填写理由。")
        votes[ident] = {"id": ident, "label": label, "note": note}
    return [votes[item["id"]] for item in items]


def submit(conn, payload, at, lead=False):
    conn.execute("BEGIN IMMEDIATE")
    row, snapshot = identity(conn, payload.get("token"))
    role, ident = row["role"], row["id"]
    if (role == "lead") != lead:
        raise SeatDenied("此操作需要对应的席位权限。")
    if type(payload.get("revision")) is not int or payload["revision"] != 1:
        raise intake.IntakeConflict("席位版本已变化，请重新读取。")
    votes = normalized_votes(payload.get("votes"), snapshot["items"], lead)
    previous = ballot(conn, ident, role)
    if previous:
        if previous["digest"] != intake.digest(votes):
            raise intake.IntakeConflict("席位意见已经提交，原意见保持冻结。")
        return result_view(conn, row, snapshot)
    if lead and any(ballot(conn, ident, reviewer) is None for reviewer in ("a", "b")):
        raise intake.IntakeConflict("需等待两个独立席位提交后再仲裁。")
    conn.execute("INSERT INTO adjudication_ballots (session_id,role,at,vote_digest,votes) VALUES (?,?,?,?,?)",
                 (ident, role, at, intake.digest(votes), intake.canonical(votes)))
    return result_view(conn, row, snapshot)


def export(conn, token):
    outcome = read(conn, token)
    if outcome["role"] != "lead":
        raise SeatDenied("仅仲裁席可导出参考集。")
    if outcome["state"] != "sealed":
        raise intake.IntakeConflict("参考集尚未完成逐项仲裁。")
    package = {key: outcome[key] for key in ("key", "at", "snapshot_digest", "snapshot", "agreement", "reviewers", "reference_counts")}
    package["adjudicated"] = outcome["own"]
    package["schema"] = SCHEMA
    return {**package, "digest": intake.digest(package)}
