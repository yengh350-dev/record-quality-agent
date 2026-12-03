"""Local web service for the synthetic inpatient record workbench."""
import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

import shift_book
import shift_round
import adjudication
import applicability
from engine import CASES, analyze_case, evaluate, get_case, record_digest, search_rules
import intake
import intake_compare
import planner
import recheck
import pilot
import release_gate
import taskdesk
from rules import DOCS, FIELDS, RULES, SOURCE, VERSION
from tools.workspace_snapshot import DB_DEFAULT, database_fingerprint
from tools.trial_workspace import trial_database, render_trial_html
from training_cases import catalog

ROOT = Path(__file__).resolve().parent
RELEASE_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
STATIC = ROOT / "static"
DATABASE = Path(os.environ.get("RECORD_QUALITY_DB", ROOT / ".local" / "reviews.sqlite3"))
MAX_BODY = 128_000
LOG = logging.getLogger(__name__)
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
DECISIONS = {"accepted": "采纳", "appealed": "申诉", "pending": "恢复待复核"}
RUN_KINDS = {"single", "batch"}
REVIEW_SCHEMA = "record-quality/run.v1"


class Conflict(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextmanager
def database():
    conn = sqlite3.connect(DATABASE, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with database() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS run_sessions (
            id INTEGER PRIMARY KEY,
            kind TEXT NOT NULL CHECK(kind IN ('single','batch')),
            at TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            case_count INTEGER NOT NULL,
            total INTEGER NOT NULL,
            high INTEGER NOT NULL,
            payload TEXT NOT NULL,
            payload_digest TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY,
            case_id TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            record_digest TEXT NOT NULL,
            total INTEGER NOT NULL,
            source TEXT NOT NULL,
            at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY,
            case_id TEXT NOT NULL,
            finding_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('accepted','appealed','pending')),
            note TEXT NOT NULL,
            at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS audit_case_finding ON audit(case_id, finding_id, id DESC);
        CREATE INDEX IF NOT EXISTS run_case ON runs(case_id, id DESC);
        """)
        shift_book.ensure_schema(conn)
        shift_round.ensure_schema(conn)
        recheck.ensure_schema(conn)
        release_gate.ensure_schema(conn)
        taskdesk.ensure_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        intake.ensure_schema(conn)
        adjudication.ensure_schema(conn)
        if "session_id" not in {column["name"] for column in conn.execute("PRAGMA table_info(runs)")}:
            conn.execute("ALTER TABLE runs ADD COLUMN session_id INTEGER REFERENCES run_sessions(id)")
        conn.execute("CREATE INDEX IF NOT EXISTS run_session_case ON runs(session_id, case_id)")
        audit_columns = {column["name"] for column in conn.execute("PRAGMA table_info(audit)")}
        for name in ("record_digest", "rule_version"):
            if name not in audit_columns:
                conn.execute(f"ALTER TABLE audit ADD COLUMN {name} TEXT")


def decisions(case_id=None, conn=None):
    if conn is None:
        with database() as con:
            return decisions(case_id, con)
    rows = conn.execute("""
            SELECT a.* FROM audit a
            JOIN (SELECT finding_id, MAX(id) id FROM audit
                WHERE (? IS NULL OR case_id = ?) GROUP BY finding_id) latest
            ON a.id = latest.id
        """, (case_id, case_id)).fetchall()
    return {item["finding_id"]: dict(item) for item in rows}


def canonical_json(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def record_runs(results, source, conn=None):
    """Commit a frozen run and its case index in one transaction."""
    if conn is None:
        with database() as workspace:
            return record_runs(results, source, workspace)
    at = timestamp()
    cases = []
    for result in results:
        case = get_case(result["case_id"])
        cases.append({
            **result, "department": case["meta"]["dept"],
            "findings": [{key: value for key, value in finding.items() if key != "disposition"}
                         for finding in result["findings"]],
        })
    payload = {
        "schema": REVIEW_SCHEMA, "synthetic": True, "kind": source, "created_at": at,
        "rule_version": results[0]["rule_version"], "cases": cases,
    }
    serialized = canonical_json(payload)
    digest = sha256(serialized.encode("utf-8")).hexdigest()
    cursor = conn.execute("""
        INSERT INTO run_sessions(kind,at,rule_version,case_count,total,high,payload,payload_digest)
        VALUES(?,?,?,?,?,?,?,?)
    """, (source, at, payload["rule_version"], len(cases),
          sum(row["summary"]["total"] for row in cases),
          sum(row["summary"]["high"] for row in cases), serialized, digest))
    session_id = cursor.lastrowid
    rows = [(r["case_id"], r["rule_version"], r["record_digest"], r["summary"]["total"], source, at, session_id)
            for r in results]
    conn.executemany(
        "INSERT INTO runs(case_id,rule_version,record_digest,total,source,at,session_id) VALUES(?,?,?,?,?,?,?)",
        rows,
    )
    return f"Q-{session_id}"


RUN_LIST = """
    SELECT 'Q-' || s.id AS run_key, s.kind, s.at, s.rule_version, s.case_count, s.total, s.high,
           1 AS snapshot_available, s.id AS order_id, NULL AS case_id
      FROM run_sessions s
     WHERE (:kind = '' OR s.kind = :kind)
       AND (:case_id = '' OR EXISTS (
           SELECT 1 FROM runs r WHERE r.session_id = s.id AND r.case_id = :case_id
       ))
    UNION ALL
    SELECT 'L-' || r.id, r.source, r.at, r.rule_version, 1, r.total, NULL,
           0, r.id, r.case_id FROM runs r
     WHERE r.session_id IS NULL AND (:kind = '' OR r.source = :kind)
       AND (:case_id = '' OR r.case_id = :case_id)
"""


def page_values(query, default=20):
    try:
        limit = int(query.get("limit", default))
        offset = int(query.get("offset", 0))
    except (TypeError, ValueError):
        raise ValueError("分页位置无效")
    if not 1 <= limit <= 100 or not 0 <= offset <= 2_000_000:
        raise ValueError("分页范围无效")
    return limit, offset


def run_history(query):
    kind = query.get("kind", "")
    case_id = query.get("case_id", "").strip().upper()
    if (kind and kind not in RUN_KINDS) or len(case_id) > 32:
        raise ValueError("运行筛选条件无效")
    limit, offset = page_values(query)
    params = {"kind": kind, "case_id": case_id, "limit": limit, "offset": offset}
    with database() as conn:
        conn.execute("BEGIN")
        total = conn.execute(f"SELECT COUNT(*) FROM ({RUN_LIST})", params).fetchone()[0]
        rows = conn.execute(f"""
            SELECT * FROM ({RUN_LIST}) ORDER BY at DESC, snapshot_available DESC, order_id DESC
            LIMIT :limit OFFSET :offset
        """, params).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item.pop("order_id")
        item["snapshot_available"] = bool(item["snapshot_available"])
        items.append(item)
    return {"runs": items, "total": total, "limit": limit, "offset": offset}


def run_detail(run_key, conn=None):
    if conn is None:
        with database() as workspace:
            return run_detail(run_key, workspace)
    prefix, separator, raw_id = run_key.partition("-")
    if not separator or prefix not in {"Q", "L"} or len(raw_id) > 18 or not raw_id.isascii() or not raw_id.isdecimal():
        raise KeyError(run_key)
    ident = int(raw_id)
    if prefix == "L":
        row = conn.execute("SELECT * FROM runs WHERE id = ? AND session_id IS NULL", (ident,)).fetchone()
        if row is None:
            raise KeyError(run_key)
        return {"run_key": run_key, "kind": row["source"], "created_at": row["at"],
                "rule_version": row["rule_version"], "snapshot_available": False,
                "case_id": row["case_id"], "record_digest": row["record_digest"], "total": row["total"]}
    row = conn.execute("SELECT payload, payload_digest FROM run_sessions WHERE id = ?", (ident,)).fetchone()
    if row is None:
        raise KeyError(run_key)
    if sha256(row["payload"].encode("utf-8")).hexdigest() != row["payload_digest"]:
        raise Conflict("运行快照校验失败，无法提供历史证据")
    return {"run_key": run_key, "snapshot_available": True, "payload_digest": row["payload_digest"],
            "snapshot": json.loads(row["payload"])}


def stored_case_rows():
    with database() as conn:
        rows = conn.execute("SELECT case_id, MAX(at) AS reviewed_at FROM runs GROUP BY case_id").fetchall()
    iterations = {row["case_id"]: row["reviewed_at"] for row in rows}
    current_decisions = decisions()
    output = []
    for case in CASES.values():
        result = analyze_case(case)
        states, pending_risk = Counter(), Counter()
        for finding in result["findings"]:
            state = disposition_for(result, current_decisions.get(finding["id"]))["decision"]
            states[state] += 1
            if state == "pending":
                pending_risk[finding["severity"]] += 1
        output.append({
            "id": case["id"], "label": case["label"], "description": case["description"],
            "meta": case["meta"], "synthetic": True, "summary": result["summary"],
            "states": dict(states), "pending_risk": dict(pending_risk), "reviewed_at": iterations.get(case["id"]),
        })
    return output


def scoped_findings(query, conn=None, *, archived=False):
    """Evaluate a scope against one consistent read of the audit ledger."""
    departments = sorted({case["meta"]["dept"] for case in CASES.values()})
    dept = query.get("dept", "")
    severity = query.get("severity", "")
    layer = query.get("layer", "")
    if ((dept and dept not in departments and not archived) or severity not in ("", "high", "medium", "low")
            or layer not in ("", "form", "content")):
        raise ValueError("未知的科室、风险或质控类型。")
    latest = decisions(conn=conn)
    rows = []
    for case in CASES.values():
        if dept and dept != case["meta"]["dept"]:
            continue
        result = analyze_case(case)
        for f in result["findings"]:
            if (severity and severity != f["severity"]) or (layer and layer != f["layer"]):
                continue
            disposition = disposition_for(result, latest.get(f["id"]))
            rows.append({"decision":disposition["decision"], "audit_scope":disposition.get("audit_scope"), "case_id":case["id"], "dept":case["meta"]["dept"], "finding_id":f["id"],
                         "rule_id":f["rule_id"], "title":f["title"], "severity":f["severity"], "layer":f["layer"],
                         "documents":list(dict.fromkeys(a["document"] for a in f["evidence"])),
                         "event_id":disposition.get("id"), "stale":disposition.get("audit_scope") == "stale",
                         "rule_version":result["rule_version"], "record_digest":result["record_digest"]})
    rank = {"high":0,"medium":1,"low":2}
    rows.sort(key=lambda row:(rank[row["severity"]],row["case_id"],row["rule_id"],row["finding_id"]))
    scope = {"dept":dept, "severity":severity, "layer":layer}
    return scope, departments, rows


def review_queue(query, conn=None):
    scope, departments, all_rows = scoped_findings(query, conn)
    rows = [{k:v for k,v in row.items() if k not in {"decision", "audit_scope"}} for row in all_rows if row["decision"] == "pending"]
    digest = sha256(canonical_json([scope,rows]).encode()).hexdigest()
    return {"rows":rows, "departments":departments, "scope":scope, "digest":digest,
            "total":len(rows), "case_count":len({r["case_id"] for r in rows}), "as_of":timestamp()}


def queue_csv(report):
    risks = {"high":"高风险", "medium":"中风险", "low":"提示"}
    layers = {"form":"形式质控","content":"内涵质控"}
    scope = report["scope"]
    yield ["待复核交班清单（合成病历）","读取时间 UTC",report["as_of"]]
    yield ["科室",scope["dept"] or "全部","风险",risks.get(scope["severity"],"全部"),
           "类型",layers.get(scope["layer"],"全部"),"发现数",report["total"],"病案数",report["case_count"]]
    yield ["清单指纹",report["digest"]]
    yield ["病案编号","科室","文书风险","质控类型","规则编号","质控发现","证据文书","状态","规则版本","病案指纹"]
    for r in report["rows"]:
        yield [r["case_id"],r["dept"],risks[r["severity"]],layers[r["layer"]],r["rule_id"],r["title"],
               "、".join(r["documents"]), "旧决定需重新核对" if r["stale"] else "待复核",
               r["rule_version"],r["record_digest"]]


def list_audit(case_id=None):
    with database() as conn:
        items = conn.execute(
            "SELECT * FROM audit WHERE (? IS NULL OR case_id = ?) ORDER BY id DESC LIMIT 2000",
            (case_id, case_id)
        ).fetchall()
    return [dict(item) for item in items]


def audit_history(query, *, exporting=False):
    case_id, decision = query.get("case_id", "").strip().upper(), query.get("decision", "")
    needle = query.get("q", "").strip()
    if len(case_id) > 32 or (decision and decision not in DECISIONS) or len(needle) > 100:
        raise ValueError("审计筛选条件无效")
    since = date.fromisoformat(query["since"]).isoformat() if query.get("since") else ""
    until = date.fromisoformat(query["until"]).isoformat() if query.get("until") else ""
    if since and until and since > until:
        raise ValueError("开始日期不能晚于结束日期")
    limit, offset = (10_000, 0) if exporting else page_values(query)
    params = {"case_id": case_id, "decision": decision, "needle": needle,
              "since": since, "until": until, "limit": limit, "offset": offset}
    condition = """
        WHERE (:case_id = '' OR case_id = :case_id)
          AND (:decision = '' OR decision = :decision)
          AND (:since = '' OR substr(at, 1, 10) >= :since)
          AND (:until = '' OR substr(at, 1, 10) <= :until)
          AND (:needle = '' OR instr(lower(finding_id || ' ' || note), lower(:needle)) > 0)
    """
    with database() as conn:
        conn.execute("BEGIN")
        total = conn.execute(f"SELECT COUNT(*) FROM audit {condition}", params).fetchone()[0]
        if exporting and total > limit:
            raise ValueError("导出最多 10000 条，请缩短日期范围后重试")
        rows = conn.execute(f"""
            SELECT * FROM audit {condition} ORDER BY id DESC LIMIT :limit OFFSET :offset
        """, params).fetchall()
    return {"events": [dict(item) for item in rows], "total": total, "limit": limit, "offset": offset}


def decision_change(case_id, finding_id, decision, note, expected_event_id=..., *,
                    expected_rule_version=..., expected_record_digest=...):
    record = analyze_case(get_case(case_id))
    if not isinstance(finding_id, str) or finding_id not in {finding["id"] for finding in record["findings"]}:
        raise KeyError("未找到该质控发现")
    if not isinstance(decision, str) or decision not in DECISIONS:
        raise ValueError("不支持该处理状态")
    if not isinstance(note, str) or len(note) > 500:
        raise ValueError("备注限 500 字")
    note = note.strip()
    if decision == "appealed" and not note:
        raise ValueError("申诉需要填写复核理由")
    if expected_event_id is not ... and expected_event_id is not None and (
        type(expected_event_id) is not int or expected_event_id < 1 or expected_event_id > 2**63 - 1
    ):
        raise ValueError("复核事件版本无效")
    if (expected_rule_version is not ... and expected_rule_version != record["rule_version"]) or (
        expected_record_digest is not ... and expected_record_digest != record["record_digest"]
    ):
        raise Conflict("病例或规则版本已更新，请核对最新证据后重试")
    now = timestamp()
    with database() as conn:
        if expected_event_id is not ...:
            conn.execute("BEGIN IMMEDIATE")
            latest = conn.execute("""
                SELECT MAX(id) FROM audit WHERE case_id = ? AND finding_id = ?
            """, (case_id, finding_id)).fetchone()[0]
            if latest != expected_event_id:
                raise Conflict("这条发现已被更新，请核对最新状态后重试")
        cursor = conn.execute(
            """INSERT INTO audit(case_id,finding_id,decision,note,at,record_digest,rule_version)
               VALUES(?,?,?,?,?,?,?)""",
            (case_id, finding_id, decision, note, now, record["record_digest"], record["rule_version"]),
        )
        key = cursor.lastrowid
    return {"id": key, "case_id": case_id, "finding_id": finding_id,
            "decision": decision, "note": note, "at": now,
            "record_digest": record["record_digest"], "rule_version": record["rule_version"]}


def disposition_for(result, previous):
    if previous is None:
        return {"decision": "pending", "note": ""}
    if previous["record_digest"] is None or previous["rule_version"] is None:
        return {**previous, "audit_scope": "legacy"}
    if (previous["record_digest"], previous["rule_version"]) == (result["record_digest"], result["rule_version"]):
        return {**previous, "audit_scope": "current"}
    return {"id": previous["id"], "decision": "pending", "note": "", "audit_scope": "stale"}


def current_review(case_id):
    case = get_case(case_id)
    result = analyze_case(case)
    states = decisions(case_id)
    for finding in result["findings"]:
        finding["disposition"] = disposition_for(result, states.get(finding["id"]))
    return result


def batch_review(ids, *, preview=False):
    if not isinstance(ids, list) or len(ids) > 100 or not ids or not all(isinstance(case_id, str) for case_id in ids):
        raise ValueError("请选择 1–100 个有效病例")
    rows = [analyze_case(get_case(case_id)) for case_id in dict.fromkeys(ids)]
    groups = {}
    for row in rows:
        dept = get_case(row["case_id"])["meta"]["dept"]
        counter = groups.setdefault(dept, Counter())
        counter.update(row["summary"])
        counter["cases"] += 1
    result = {"cases": len(rows), "departments": [{"name": dept, **dict(stat)} for dept, stat in sorted(groups.items())],
              "results": [{"case_id": row["case_id"], "summary": row["summary"]} for row in rows],
              "elapsed_ms": round(sum(result["elapsed_ms"] for result in rows), 3)}
    if not preview:
        result["run_key"] = record_runs(rows, "batch")
    return result


def csv_bytes(rows):
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerows([[cell(value) for value in row] for row in rows])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "RecordQuality"
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def log_message(self, fmt, *args):
        LOG.debug(fmt, *args)

    def dispatch(self, method):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        try:
            if not self.allowed_request(method):
                self.close_connection = True
                self.json({"error": "工作台仅接受来自配置地址的同源操作。"}, HTTPStatus.FORBIDDEN)
                return
            if method == "GET" and not path.startswith("/api/"):
                self.static(path)
                return
            intake_post = path.rstrip("/") in {"/api/intake/preview", "/api/intake/archive"}
            payload = self.body(strict=intake_post) if method == "POST" else {}
            self.api(method, path.strip("/").split("/"), query, payload)
        except KeyError:
            self.json({"error": "没有找到指定病例、发现或页面。"}, HTTPStatus.NOT_FOUND)
        except adjudication.SeatDenied as exc:
            self.json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
        except (Conflict, shift_book.HandoverConflict, recheck.RecheckConflict, intake.IntakeConflict) as exc:
            self.json({"error": str(exc)}, HTTPStatus.CONFLICT)
        except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
            self.json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except BrokenPipeError:
            return
        except Exception:
            LOG.exception("request error")
            self.json({"error": "本地服务暂时无法完成操作。"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def allowed_request(self, method):
        host = self.headers.get("Host", "")
        try:
            hostname = urlsplit("//" + host).hostname
        except ValueError:
            return False
        if hostname not in ALLOWED_HOSTS:
            return False
        if method == "GET":
            return True
        if self.headers.get_content_type() != "application/json":
            return False
        origin = self.headers.get("Origin")
        fetch_site = self.headers.get("Sec-Fetch-Site")
        return (origin is None or origin == "http://" + host) and fetch_site != "cross-site"

    def body(self, strict=False):
        limit = intake.OUTER_LIMIT if strict else MAX_BODY
        raw_length = self.headers.get("Content-Length", "0")
        if not raw_length.isascii() or not raw_length.isdigit() or len(raw_length) > 8 or int(raw_length) > limit:
            self.close_connection = True
            raise ValueError("请求大小无效或超过限制")
        body = self.rfile.read(int(raw_length))
        if strict:
            try:
                payload = intake.decode(body.decode("utf-8"), limit)
            except UnicodeError:
                raise ValueError("请求必须使用 UTF-8 编码。") from None
        else:
            payload = json.loads(body) if body else {}
        if not isinstance(payload, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return payload

    def api(self, method, path, query, payload):
        if not path or path.pop(0) != "api":
            raise KeyError()
        key = tuple(path)
        if method == "GET" and key == ("trial-checks",):
            is_trial = DATABASE.resolve() == trial_database(ROOT / DB_DEFAULT)
            self.json({**pilot.report(), "release_version": RELEASE_VERSION, "workspace_mode": "trial" if is_trial else "regular"})
        elif method == "GET" and key == ("health",):
            self.json({"ok": True, "rule_version": VERSION, "synthetic_only": True,
                       "release_version": RELEASE_VERSION, "field_trial": DATABASE.resolve() == trial_database(ROOT / DB_DEFAULT),
                       "workspace_fingerprint": database_fingerprint(DATABASE)})
        elif method == "GET" and key == ("planner",):
            self.json({"scenarios": catalog()})
        elif method == "GET" and len(path) == 2 and path[0] == "planner":
            raw_budget = query.get("budget", "3")
            if len(raw_budget) != 1 or not raw_budget.isascii() or not raw_budget.isdigit():
                raise ValueError("字段预算格式无效。")
            raw_locked = query.get("locked", "")
            if len(raw_locked) > 500:
                raise ValueError("锁定字段超出范围。")
            locked = tuple(sorted(set(raw_locked.split(",")))) if raw_locked else ()
            self.json(planner.case_plan(path[1].upper(), int(raw_budget), locked))
        elif method == "GET" and key == ("cases",):
            self.json({"cases": stored_case_rows(), "documents": DOCS, "fields": FIELDS})
        elif method == "GET" and key in {("review-queue",), ("export", "review-queue")}:
            report = review_queue(query)
            if key[0] == "export":
                if query.get("digest") and query["digest"] != report["digest"]:
                    raise Conflict("待复核清单已变化，请刷新后再导出。")
                self.send(csv_bytes(queue_csv(report)), "text/csv; charset=utf-8", download="pending-review.csv")
            else:
                self.json(report)
        elif path and path[0] == "handovers":
            with database() as conn:
                conn.execute("BEGIN IMMEDIATE" if method == "POST" else "BEGIN")
                if key == ("handovers",) and method == "POST":
                    result = shift_book.freeze(conn, payload, review_queue)
                elif key == ("handovers",) and method == "GET":
                    limit, offset = page_values(query)
                    result = shift_book.list_entries(conn, limit, offset)
                elif len(path) == 2 and method == "GET":
                    result = shift_book.compare(conn, path[1], scoped_findings, timestamp)
                    result["round"] = shift_round.worklist(conn,result)
                elif len(path) == 3 and path[2] == "followups" and method == "POST":
                    result = shift_round.save(conn,path[1],payload,shift_book.compare,scoped_findings,timestamp)
                elif len(path) == 3 and path[2] == "followups" and method == "GET":
                    limit,offset = page_values(query)
                    result = shift_round.history(conn,path[1],limit,offset)
                elif len(path) == 3 and path[2] == "receipt" and method == "POST":
                    result = shift_book.receive(conn, path[1], payload, scoped_findings, timestamp)
                else:
                    raise KeyError()
            self.json(result)
        elif method == "GET" and len(path) == 3 and key[:2] == ("export", "handover-receipt"):
            with database() as conn:
                saved = shift_book.get_entry(conn, path[2])
            if saved["receipt"] is None:
                raise Conflict("当前底单还没有接班登记。")
            self.send(canonical_json(saved).encode("utf-8"), "application/json; charset=utf-8", download=path[2]+"-receipt.json")
        elif method == "GET" and len(path) == 3 and key[:2] == ("export", "handover"):
            with database() as conn:
                saved = shift_book.get_entry(conn, path[2])
            frozen = saved["sheet"]
            heading = [["交班簿", path[2], "交出班次", frozen["shift"], "底单校验", saved["fingerprint"]]]
            self.send(csv_bytes([*heading, *queue_csv(frozen)]), "text/csv; charset=utf-8", download=path[2]+".csv")
        elif method == "GET" and key == ("rules",):
            self.json({"rules": search_rules(query.get("q", ""), query.get("layer", "")), "version": VERSION})
        elif method == "GET" and key == ("knowledge",):
            rules = search_rules(query.get("q", ""))
            unique = dict.fromkeys(rule["source_id"] for rule in rules)
            self.json({"sources": [{"id": ident, **SOURCE[ident]} for ident in unique], "rules": rules[:30], "version": VERSION})
        elif method == "GET" and key == ("evaluation",):
            self.json(evaluate())
        elif method == "GET" and key in {("applicability",), ("export", "applicability")}:
            report = self.applicability_report(query)
            if key[0] == "export":
                if query.get("digest") and query["digest"] != report["report_digest"]:
                    raise Conflict("矩阵范围已变化，请刷新后导出。")
                rows = applicability.csv_matrix(report, query.get("state", ""), query.get("changes_only") == "1")
                self.send(csv_bytes(rows), "text/csv; charset=utf-8", download="qc-rule-coverage.csv")
            else:
                self.json(report)
        elif method == "GET" and key == ("applicability", "cell"):
            self.json(self.applicability_cell(query))
        elif path and (path[0] == "release-gate" or path[:2] == ["export", "release-gate"]):
            self.release_gate_api(method, path, payload)
        elif path and path[0] == "tasks":
            self.task_api(method, path, query, payload)
        elif path and (path[0] == "intake" or path[:2] == ["export", "intake"]):
            self.intake_api(method, path, query, payload)
        elif path and path[0] == "adjudication":
            self.adjudication_api(method, path, payload)
        elif method == "GET" and key == ("runs",):
            self.json(run_history(query))
        elif method == "GET" and len(path) == 2 and path[0] == "runs":
            self.json(run_detail(path[1]))
        elif method == "GET" and len(path) == 3 and path[:2] == ["export", "runs"]:
            bundle = run_detail(path[2])
            if not bundle["snapshot_available"]:
                raise Conflict("历史记录只有摘要，无法导出缺陷快照")
            self.send(canonical_json(bundle).encode("utf-8"), "application/json; charset=utf-8",
                      download=f"record-quality-{bundle['run_key']}.json")
        elif path and (path[0] == "rechecks" or path[:2] == ["export", "rechecks"]):
            self.recheck_api(method, path, query, payload)
        elif method == "GET" and key == ("audit",):
            self.json(audit_history(query))
        elif method == "GET" and key == ("export", "audit"):
            rows = [["时间 UTC", "病例", "发现", "操作", "说明", "规则版本", "病例指纹"]]
            for item in audit_history(query, exporting=True)["events"]:
                rows.append([item["at"], item["case_id"], item["finding_id"], DECISIONS[item["decision"]],
                             item["note"], item["rule_version"] or "历史未记录", item["record_digest"] or ""])
            self.send(csv_bytes(rows), "text/csv; charset=utf-8", download="qc-audit.csv")
        elif method == "POST" and key == ("batch",):
            self.json(batch_review(payload.get("case_ids", list(CASES)), preview=payload.get("preview_only") is True))
        elif method == "GET" and len(path) == 2 and path[0] == "cases":
            case_id = path[1].upper()
            self.json({**get_case(case_id), "case": get_case(case_id), "review": current_review(case_id),
                       "audit": list_audit(case_id), "documents": DOCS, "fields": FIELDS})
        elif method == "POST" and len(path) == 3 and path[0] == "cases":
            case_id, action = path[1].upper(), path[2]
            if action == "review":
                result = current_review(case_id)
                if payload.get("preview_only") is not True:
                    result["run_key"] = record_runs([result], "single")
                self.json(result)
            elif action == "feedback":
                self.json(decision_change(case_id, payload.get("finding_id"), payload.get("decision"),
                                          payload.get("note", ""), payload.get("expected_event_id", ...),
                                          expected_rule_version=payload.get("expected_rule_version", ...),
                                          expected_record_digest=payload.get("expected_record_digest", ...)),
                          HTTPStatus.CREATED)
            else:
                raise KeyError()
        else:
            raise KeyError()

    def intake_api(self, method, path, query, payload):
        key = tuple(path)
        if path[:2] == ["intake", "compare"] or key == ("export", "intake", "compare"):
            self.intake_compare_api(method, key, query)
        elif method == "GET" and key == ("intake",):
            with database() as conn:
                self.json({**intake.contract(), "archives": intake.history(conn)})
        elif method == "GET" and key in {("intake", "example"), ("intake", "followup-example")}:
            followup = key[-1] == "followup-example"
            self.send(canonical_json(intake.example(followup)).encode("utf-8"), "application/json; charset=utf-8",
                      download=f"record-quality-intake-{key[-1]}.json")
        elif method == "POST" and key == ("intake", "preview"):
            self.json(intake.preview(payload))
        elif method == "POST" and key == ("intake", "archive"):
            with database() as conn:
                archive, created = intake.save(conn, payload, timestamp())
            self.json(archive, HTTPStatus.CREATED if created else HTTPStatus.OK)
        elif method == "GET" and (len(path) == 2 and path[0] == "intake" or
                                  len(path) == 3 and path[:2] == ["export", "intake"]):
            with database() as conn:
                archive = intake.load(conn, path[-1])
            if path[0] == "export":
                self.send(canonical_json(archive).encode("utf-8"), "application/json; charset=utf-8",
                          download=f"record-quality-intake-{archive['key']}.json")
            else:
                self.json(archive)
        else:
            raise KeyError()

    def intake_compare_api(self, method, key, query):
        if method == "POST" and key == ("intake", "compare", "demo"):
            with database() as conn:
                keys = intake_compare.demo(conn, timestamp())
            self.json(keys)
        elif method == "GET" and key == ("intake", "compare") and not query:
            with database() as conn:
                self.json({"archives": intake.history(conn)})
        elif method == "GET" and key in {("intake", "compare"), ("intake", "compare", "cell"), ("export", "intake", "compare")}:
            with database() as conn:
                before, after, report = intake_compare.pair_request(conn, query, pinned=key != ("intake", "compare"))
            if key[-1] == "cell":
                self.json(intake_compare.cell(before, after, query.get("case_id", ""), query.get("rule_id", "")))
            elif key[0] == "export":
                self.send(canonical_json(report).encode("utf-8"), "application/json; charset=utf-8",
                          download=f"record-quality-compare-{before['key']}-{after['key']}.json")
            else:
                self.json(report)
        else:
            raise KeyError()

    def adjudication_api(self, method, path, payload):
        key = tuple(path)
        with database() as conn:
            if method == "GET" and key == ("adjudication",):
                result = {"archives": intake.history(conn), "max_items": adjudication.MAX_ITEMS,
                          "labels": adjudication.LABELS}
            elif method == "POST" and key == ("adjudication", "create"):
                result = adjudication.create_from_request(conn, payload, timestamp())
            elif method == "POST" and key == ("adjudication", "demo"):
                result = adjudication.demo(conn, timestamp())
            elif method == "POST" and key == ("adjudication", "read"):
                result = adjudication.read(conn, payload.get("token"))
            elif method == "POST" and key in {("adjudication", "submit"), ("adjudication", "finalize")}:
                result = adjudication.submit(conn, payload, timestamp(), lead=key[-1] == "finalize")
            elif method == "POST" and key == ("adjudication", "export"):
                result = adjudication.export(conn, payload.get("token"))
            else:
                raise KeyError()
        status = HTTPStatus.CREATED if key[-1] in {"create", "demo"} else HTTPStatus.OK
        self.json(result, status)

    def task_api(self, method, path, query, payload):
        now = datetime.now(timezone.utc)
        key = tuple(path)
        if method == "GET" and key == ("tasks",):
            limit, offset = page_values(query)
            with database() as conn:
                result = taskdesk.queue(conn, now, query.get("status",""),query.get("severity",""),query.get("q",""),limit,offset)
            self.json(result)
        elif method == "GET" and len(path) == 2:
            with database() as conn:
                conn.execute("BEGIN")
                item = taskdesk.detail(conn,taskdesk.lookup(conn,path[1]),now)
            self.json(item)
        elif method == "POST" and key == ("tasks","from-run"):
            run_key, case_id, finding_id = (payload.get(field) for field in ("run_key","case_id","finding_id"))
            if not isinstance(run_key,str) or any(value is not None and not isinstance(value,str) for value in (case_id,finding_id)):
                raise ValueError("请选择运行快照及可选病例或发现。")
            with database() as conn:
                conn.execute("BEGIN IMMEDIATE")
                result = taskdesk.import_issues(conn,run_detail(run_key,conn),now.isoformat(timespec="milliseconds"),case_id,finding_id)
            self.json(result)
        elif method == "POST" and key == ("tasks","demo"):
            demo_ids = ("RX-001","RX-002","RX-003","RX-004","RX-007","RX-008")
            samples = [analyze_case(get_case(case_id)) for case_id in demo_ids]
            demo_key = recheck.digest([VERSION, *[result["record_digest"] for result in samples]])
            at = now.isoformat(timespec="milliseconds")
            with database() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT run_key FROM remediation_demo_runs WHERE key=?",(demo_key,)).fetchone()
                if row:
                    run_key = row["run_key"]
                else:
                    run_key = record_runs(samples,"batch",conn)
                    conn.execute("INSERT INTO remediation_demo_runs(key,run_key) VALUES(?,?)",(demo_key,run_key))
                result = taskdesk.import_issues(conn,run_detail(run_key,conn),at)
                sample = get_case("RX-001")
                changes = {"admission.chief":"虚构主诉：复核示例文书的录入内容。",
                           "discharge.procedure_side":sample["docs"]["procedure"]["side"]}
                comparison = recheck.compare("RX-001",changes,record_digest(sample))
                proof = recheck.save(conn,comparison,recheck.digest(comparison),at)
                result["example_proof"] = proof["key"]
            self.json(result)
        elif method == "POST" and len(path) == 3 and path[2] == "transition":
            with database() as conn:
                conn.execute("BEGIN IMMEDIATE")
                result = taskdesk.transition(conn,path[1],payload,now)
            self.json(result)
        else:
            raise KeyError()

    def release_gate_api(self, method, path, payload):
        key = tuple(path)
        if method == "GET" and key == ("release-gate",):
            with database() as conn:
                history = release_gate.rows(conn)
            self.json({"schema": release_gate.SCHEMA, "rule_version": VERSION, "settings": release_gate.SETTINGS,
                       "presets": release_gate.PRESETS, "history": history})
        elif method == "POST" and key in {("release-gate", "preview"), ("release-gate", "save")}:
            result = release_gate.compare(payload.get("config"))
            if key[-1] == "preview":
                self.json({"report": result, "report_digest": recheck.digest(result)})
                return
            with database() as conn:
                archive = release_gate.save(conn, result, payload.get("report_digest"), timestamp())
            self.json(archive, HTTPStatus.CREATED)
        elif method == "GET" and len(path) == 2 and path[0] == "release-gate":
            with database() as conn:
                archive = release_gate.load(conn, path[1])
            self.json(archive)
        elif method == "GET" and len(path) == 3 and path[:2] == ["export", "release-gate"]:
            with database() as conn:
                archive = release_gate.load(conn, path[2])
            self.send(canonical_json(archive).encode("utf-8"), "application/json; charset=utf-8",
                      download=f"record-quality-release-{archive['key']}.json")
        elif method == "POST" and len(path) == 3 and path[0] == "release-gate" and path[2] == "replay":
            with database() as conn:
                archive = release_gate.load(conn, path[1])
            self.json(release_gate.replay(archive))
        else:
            raise KeyError()

    def applicability_report(self, query):
        selected = applicability.cohort(query.get("department", ""), query.get("cases", ""))
        rules = applicability.rule_scope(query.get("layer", ""), query.get("q", ""))
        comparison = query.get("comparison", "")
        archive_list = query.get("archives", "")
        if comparison not in {"", "demo"} or len(archive_list) > 1000:
            raise ValueError("对照来源无效。")
        keys = archive_list.split(",") if archive_list else []
        if keys:
            with database() as conn:
                conn.execute("BEGIN")
                overlays = applicability.overlays_for(selected, comparison == "demo", keys, conn)
        else:
            overlays = applicability.overlays_for(selected, comparison == "demo", keys, None)
        report = applicability.matrix(selected, rules, overlays)
        report["report_digest"] = recheck.digest(report)
        return report

    def applicability_cell(self, query):
        rule = applicability.RULE_BY_ID[query.get("rule_id", "")]
        case = get_case(query.get("case_id", "").upper())
        baseline_digest = record_digest(case)
        if any(query.get(key, expected) != expected for key, expected in
               (("record_digest", baseline_digest), ("rule_version", VERSION), ("schema", applicability.SCHEMA))):
            raise Conflict("规则或病例版本已变化，请重新运行批量矩阵。")
        result = {
            "case_id": case["id"], "rule": {key: rule[key] for key in ("id", "title", "layer", "severity", "source")},
            "rule_version": VERSION, "record_digest": baseline_digest, "before": applicability.details(case, rule),
        }
        origin = query.get("origin", "")
        if origin:
            if origin == "demo":
                revised, reference = applicability.replay_source(case)
            else:
                with database() as conn:
                    archived = recheck.load(conn, origin)
                revised, reference = applicability.replay_source(case, archived)
            revised_digest = record_digest(revised)
            if query.get("revised_digest", revised_digest) != revised_digest:
                raise Conflict("复查版本已变化，请重新运行批量矩阵。")
            result.update(after=applicability.details(revised, rule), origin=reference, revised_digest=revised_digest)
        return result

    def recheck_api(self, method, path, query, payload):
        key = tuple(path)
        if method == "GET" and key == ("rechecks",):
            case_id = query.get("case_id", "").strip().upper()
            if case_id and not re.fullmatch(r"RX-[0-9]{3}", case_id):
                raise ValueError("病例编号无效。")
            limit, offset = page_values(query, default=8)
            with database() as conn:
                history = recheck.history(conn, case_id, limit, offset)
            self.json(history)
        elif method == "GET" and len(path) == 3 and path[0] == "rechecks" and path[2] == "registrations":
            with database() as conn:
                self.json(taskdesk.recheck_registrations(conn, path[1]))
        elif method == "GET" and len(path) == 3 and path[:2] == ["rechecks", "cases"]:
            self.json(recheck.workspace(path[2].upper()))
        elif method == "GET" and len(path) == 2:
            with database() as conn:
                bundle = recheck.load(conn, path[1])
            self.json(bundle)
        elif method == "GET" and len(path) == 3 and path[:2] == ["export", "rechecks"]:
            with database() as conn:
                bundle = recheck.load(conn, path[2])
            self.send(canonical_json(bundle).encode("utf-8"), "application/json; charset=utf-8",
                      download=f"record-quality-recheck-{bundle['key']}.json")
        elif method == "POST" and key in {("rechecks", "preview"), ("rechecks", "save")}:
            case_id = payload.get("case_id")
            if not isinstance(case_id, str):
                raise ValueError("请选择模拟病例。")
            if payload.get("synthetic_only") is not True:
                raise ValueError("请确认仅在内置模拟病例中填写虚构内容。")
            comparison = recheck.compare(case_id.upper(), payload.get("edits"), payload.get("baseline_digest"))
            if "plan_origin" in payload:
                comparison["plan_origin"] = planner.verified_origin(case_id.upper(), payload["plan_origin"],
                    payload["edits"], comparison["proposed"]["record_digest"])
            if key[1] == "preview":
                self.json({"payload_digest": recheck.digest(comparison), "comparison": comparison})
                return
            with database() as conn:
                bundle = recheck.save(conn, comparison, payload.get("payload_digest"), timestamp())
            self.json(bundle, HTTPStatus.CREATED)
        else:
            raise KeyError()

    def static(self, path):
        if path in ("/", "/guide"):
            relative = "index.html"
        elif path.startswith("/static/"):
            relative = path.removeprefix("/static/")
        else:
            raise KeyError()
        target = (STATIC / relative).resolve()
        if not target.is_relative_to(STATIC) or not target.is_file():
            raise KeyError()
        guessed = mimetypes.guess_type(target)[0] or "application/octet-stream"
        payload = target.read_bytes()
        if target.name in ("index.html", "pilot.html") and DATABASE.resolve() == trial_database(ROOT / DB_DEFAULT):
            payload = render_trial_html(payload, target.name)
        self.send(payload, guessed + ("; charset=utf-8" if guessed.startswith("text/") else ""))

    def json(self, payload, status=HTTPStatus.OK):
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send(content, "application/json; charset=utf-8", status)

    def send(self, content, mime, status=HTTPStatus.OK, download=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(content)


def main():
    parser = argparse.ArgumentParser(description="病案镜 · 合成病历质控工作台")
    parser.add_argument("--port", type=int, default=8012)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    if args.host not in {"0.0.0.0", "::"}:
        ALLOWED_HOSTS.add(args.host.lower())
    ALLOWED_HOSTS.update(host.strip().lower() for host in os.environ.get("RECORD_QUALITY_ALLOWED_HOSTS", "").split(",") if host.strip())
    init_db()
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        print(f"病案镜 http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
