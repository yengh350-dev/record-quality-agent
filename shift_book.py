"""Immutable pending lists and local receiving records for synthetic chart handovers."""
import hashlib
import json
import re


class HandoverConflict(ValueError):
    pass


SHIFTS = {"早班", "中班", "夜班", "值班"}
GROUPS = ("pending", "registered", "unmatched", "added")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS shift_handovers (
        id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, frozen TEXT NOT NULL, fingerprint TEXT NOT NULL,
        receipt TEXT, receipt_digest TEXT, CHECK ((receipt IS NULL) = (receipt_digest IS NULL))
    )""")


def number(key):
    if not re.fullmatch(r"H-[1-9][0-9]{0,17}", key):
        raise KeyError(key)
    return int(key[2:])


def checked(raw, expected):
    if digest(raw) != expected:
        raise HandoverConflict("交班档案校验失败，请从已核验的工作库备份恢复。")
    return json.loads(raw)


def get_entry(conn, key):
    row = conn.execute("SELECT * FROM shift_handovers WHERE id=?", (number(key),)).fetchone()
    if row is None:
        raise KeyError(key)
    return {"id":key, "sheet":checked(row["frozen"], row["fingerprint"]), "fingerprint":row["fingerprint"],
            "receipt":checked(row["receipt"], row["receipt_digest"]) if row["receipt"] is not None else None,
            "receipt_digest":row["receipt_digest"]}


def freeze(conn, payload, queue):
    if not isinstance(payload, dict) or set(payload) != {"token","scope","digest","shift"}:
        raise ValueError("请从当前交班单冻结已核对的筛选范围。")
    token, scope, expected, shift = (payload[k] for k in ("token","scope","digest","shift"))
    if (not isinstance(token,str) or not re.fullmatch(r"[a-zA-Z0-9-]{12,80}",token)
            or not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected)
            or not isinstance(scope,dict) or set(scope) != {"dept","layer","severity"}
            or not all(isinstance(v,str) for v in scope.values()) or not isinstance(shift,str) or shift not in SHIFTS):
        raise ValueError("交班班次、范围或清单校验信息无效。")
    existing = conn.execute("SELECT id FROM shift_handovers WHERE token=?",(token,)).fetchone()
    if existing:
        key = "H-"+str(existing["id"])
        sheet = get_entry(conn,key)["sheet"]
        if (sheet["scope"],sheet["digest"],sheet["shift"]) != (scope,expected,shift):
            raise HandoverConflict("同次保存请求的内容已变化，请重新核对。")
        return {"id":key}
    current = queue(scope,conn)
    if current["digest"] != expected:
        raise HandoverConflict("待办已变化，请刷新交班单，核对后再冻结。")
    current.pop("departments")
    raw = encode({**current,"shift":shift,"schema":"synthetic-handover/v1"})
    cursor = conn.execute("INSERT INTO shift_handovers(token,frozen,fingerprint) VALUES(?,?,?)",(token,raw,digest(raw)))
    return {"id":"H-"+str(cursor.lastrowid)}


def list_entries(conn, limit, offset):
    total = conn.execute("SELECT COUNT(*) FROM shift_handovers").fetchone()[0]
    items = []
    for row in conn.execute("SELECT id,frozen,fingerprint,receipt IS NOT NULL received FROM shift_handovers ORDER BY id DESC LIMIT ? OFFSET ?",(limit,offset)):
        sheet = checked(row["frozen"],row["fingerprint"])
        items.append({**{k:sheet[k] for k in ("shift","as_of","scope","total")}, "id":"H-"+str(row["id"]),
                      "received":bool(row["received"])})
    return {"items":items, "total":total, "offset":offset, "limit":limit}


def identity(row):
    return (row["case_id"],row["finding_id"],row["record_digest"],row["rule_version"])


def reconcile(sheet, findings):
    current = {identity(row):row for row in findings}
    old_keys = {identity(row) for row in sheet["rows"]}
    groups = {key:[] for key in GROUPS}
    for before in sheet["rows"]:
        now = current.get(identity(before))
        if now is None or (now["decision"] != "pending" and now.get("audit_scope") == "legacy"):
            groups["unmatched"].append(before)
        elif now["decision"] == "pending":
            groups["pending"].append({**now,"event_changed":bool(now["event_id"] != before["event_id"] and not now["stale"])})
        else:
            groups["registered"].append(now)
    groups["added"] = [row for row in findings if row["decision"] == "pending" and identity(row) not in old_keys]
    return groups


def compare(conn, key, scoped_findings, clock):
    entry = get_entry(conn,key)
    sheet = entry["sheet"]
    _, _, findings = scoped_findings(sheet["scope"],conn, archived=True)
    groups = reconcile(sheet,findings)
    entry["current"] = {"as_of":clock(), "groups":groups, "digest":digest(encode([entry["fingerprint"],groups]))}
    return entry


def receive(conn, key, payload, scoped_findings, clock):
    if (not isinstance(payload,dict) or set(payload) != {"digest","shift"}
            or not isinstance(payload["digest"],str) or not re.fullmatch("[0-9a-f]{64}",payload["digest"])
            or not isinstance(payload["shift"],str) or payload["shift"] not in SHIFTS):
        raise ValueError("请核对接班班次与对照记录。")
    entry = compare(conn,key,scoped_findings,clock)
    if entry["receipt"] is not None:
        record = entry["receipt"]
        if (record["digest"],record["shift"]) != (payload["digest"],payload["shift"]):
            raise HandoverConflict("此底单已有接班登记，请刷新查看。")
        return {"id":key}
    live = entry["current"]
    if payload["digest"] != live["digest"]:
        raise HandoverConflict("待办或复核决定已变化，请刷新对照后再登记。")
    receipt = encode({**live, "shift":payload["shift"], "handover":key, "sheet_digest":entry["fingerprint"]})
    conn.execute("UPDATE shift_handovers SET receipt=?,receipt_digest=? WHERE id=?",(receipt,digest(receipt),number(key)))
    return {"id":key}
