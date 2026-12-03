"""Pending clinical-document reviews and independently recorded handover follow-ups."""
import re

from shift_book import HandoverConflict, encode, number

RISK_ORDER = {"high": 0, "medium": 1, "low": 2}


def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS shift_followups (
        id INTEGER PRIMARY KEY, handover INTEGER NOT NULL REFERENCES shift_handovers(id),
        finding TEXT NOT NULL, record_digest TEXT NOT NULL, rule_version TEXT NOT NULL, audit_event INTEGER NOT NULL,
        action TEXT NOT NULL CHECK(action IN ('hold','resume')), note TEXT NOT NULL, at TEXT NOT NULL,
        token TEXT NOT NULL, request TEXT NOT NULL, UNIQUE(handover,token))""")
    conn.execute("""CREATE INDEX IF NOT EXISTS shift_followup_scope ON shift_followups
        (handover, finding,record_digest,rule_version,audit_event,id DESC)""")


def rank(row):
    return (RISK_ORDER[row["severity"]], 0 if row["source"] == "added" else 1,
            row["case_id"], row["rule_id"], row["finding_id"])


def event_key(row):
    return row["finding_id"], row["record_digest"], row["rule_version"], row["event_id"] or 0


def worklist(conn, entry):
    handover = number(entry["id"])
    markers = conn.execute("""SELECT f.* FROM shift_followups f JOIN
        (SELECT MAX(id) latest FROM shift_followups WHERE handover=? GROUP BY finding,record_digest,rule_version,audit_event) u
        ON u.latest=f.id""", (handover,)).fetchall()
    latest = {(r["finding"],r["record_digest"],r["rule_version"],r["audit_event"]):r for r in markers}
    ready, held = [], []
    for source in ("pending","added"):
        for row in entry["current"]["groups"][source]:
            marker = latest.get(event_key(row))
            item = {**row, "source":source, "marker_id":marker["id"] if marker else 0}
            if marker and marker["action"] == "hold":
                held.append({**item,"note":marker["note"],"marked_at":marker["at"]})
            else:
                ready.append(item)
    return {"ready":sorted(ready,key=rank), "held":sorted(held,key=rank)}


def history(conn, key, limit, offset):
    handover = number(key)
    if conn.execute("SELECT id FROM shift_handovers WHERE id=?", (handover,)).fetchone() is None:
        raise KeyError(key)
    total = conn.execute("SELECT COUNT(*) FROM shift_followups WHERE handover=?", (handover,)).fetchone()[0]
    rows = conn.execute("""SELECT id,at,finding,rule_version,action,note FROM shift_followups
        WHERE handover=? ORDER BY id DESC LIMIT ? OFFSET ?""",(handover,limit,offset))
    return {"items":[dict(r) for r in rows],"total":total,"limit":limit,"offset":offset}


def validated(payload):
    fields = {"token","finding_id","record_digest","rule_version","event_id","marker_id","action","note"}
    if not isinstance(payload,dict) or set(payload)!=fields:
        raise ValueError("请重新打开当前发现，检查跟进登记字段。")
    if (not all(isinstance(payload[k],str) for k in ("token","finding_id","record_digest","rule_version","action","note"))
            or not re.fullmatch(r"[a-zA-Z0-9-]{12,80}",payload["token"])
            or not re.fullmatch("[0-9a-f]{64}",payload["record_digest"])
            or len(payload["finding_id"])>200 or len(payload["rule_version"])>100
            or (payload["event_id"] is not None and (type(payload["event_id"]) is not int or payload["event_id"]<1))
            or type(payload["marker_id"]) is not int or payload["marker_id"]<0 or payload["action"] not in {"hold","resume"}):
        raise ValueError("跟进登记的标识或版本信息无效。")
    note=payload["note"].strip()
    if len(note)>240 or (payload["action"]=="hold")!=bool(note) or any(ord(ch)<32 and ch!="\n" for ch in note):
        raise ValueError("请填写 1 至 240 字的待核事项；放回本轮无需填写便笺。")
    return {**payload,"note":note}


def save(conn,key,payload,compare,scoped_findings,clock):
    data=validated(payload)
    handover=number(key)
    serialized=encode(data)
    repeat=conn.execute("SELECT id,request FROM shift_followups WHERE handover=? AND token=?",(handover,data["token"])).fetchone()
    if repeat:
        if repeat["request"]!=serialized:
            raise HandoverConflict("同次保存的内容已变化，请刷新核对。")
        return {"id":repeat["id"]}
    entry=compare(conn,key,scoped_findings,clock)
    bucket="ready" if data["action"]=="hold" else "held"
    target=next((r for r in worklist(conn,entry)[bucket] if r["finding_id"]==data["finding_id"]),None)
    if target is None or any(target[k]!=data[k] for k in ("record_digest","rule_version","event_id","marker_id")):
        raise HandoverConflict("此项的复核状态、便笺或版本已变化，请刷新核对。")
    finding,record,rule,event=event_key(target)
    cursor=conn.execute("""INSERT INTO shift_followups
        (handover,finding,record_digest,rule_version,audit_event,action,note,at,token,request)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",(handover,finding,record,rule,event,data["action"],data["note"],clock(),data["token"],serialized))
    return {"id":cursor.lastrowid}
