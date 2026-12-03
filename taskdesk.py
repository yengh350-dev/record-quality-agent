"""Synthetic remediation work items, evidence validation, and bounded dispatch planning."""
from collections import Counter
from datetime import datetime, timedelta
import json
from math import floor
import re

import applicability
from engine import get_case, record_digest
import recheck
from rules import VERSION

SCHEMA = "record-quality/tasks.v1"
STATE = {
    "open":"待分派", "assigned":"已分派", "processing":"处理中", "blocked":"阻塞",
    "review":"待复核", "closed":"复核关闭",
}
LANES = {"desk-a":"整改席 A", "desk-b":"整改席 B"}
REVIEWER = "review"
TRANSITIONS = {
    "assign": (("open","assigned"),"assigned"),
    "start": (("assigned",),"processing"),
    "block": (("processing",),"blocked"),
    "unblock": (("blocked",),"processing"),
    "submit": (("processing",),"review"),
    "return": (("review",),"processing"),
    "close": (("review",),"closed"),
    "reopen": (("closed",),"open"),
}
NOTE_REQUIRED = {"block","return","reopen"}
REVIEW_ACTIONS = {"assign","return","close","reopen"}
TARGET_MINUTES = {"high":120,"medium":480,"low":1440}
RISK_SCORE = {"high":90,"medium":48,"low":18}
WEIGHTS = {"high":9,"medium":3,"low":1}
MAX_PLAN = 8


def ensure_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS remediation_tasks(
          id INTEGER PRIMARY KEY,
          case_id TEXT NOT NULL, finding_id TEXT NOT NULL, rule_id TEXT NOT NULL,
          record_digest TEXT NOT NULL, rule_version TEXT NOT NULL,
          run_key TEXT NOT NULL, run_digest TEXT NOT NULL, department TEXT NOT NULL,
          title TEXT NOT NULL, severity TEXT NOT NULL,
          finding TEXT NOT NULL, finding_digest TEXT NOT NULL,
          status TEXT NOT NULL, assignee TEXT, revision INTEGER NOT NULL,
          due_at TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          recheck_key TEXT, proof TEXT,
          UNIQUE(case_id,finding_id,record_digest,rule_version)
        );
        CREATE TABLE IF NOT EXISTS remediation_events(
          id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES remediation_tasks(id),
          revision INTEGER NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
          from_state TEXT, to_state TEXT NOT NULL, assignee TEXT, note TEXT NOT NULL,
          at TEXT NOT NULL, request_key TEXT NOT NULL, request_digest TEXT NOT NULL,
          recheck_key TEXT, proof TEXT,
          UNIQUE(task_id,revision), UNIQUE(task_id,request_key)
        );
        CREATE TABLE IF NOT EXISTS remediation_demo_runs(key TEXT PRIMARY KEY, run_key TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS remediation_task_filter ON remediation_tasks(status,assignee,id);
    """)


def select_issues(bundle, case_id=None, finding_id=None):
    snapshot = bundle.get("snapshot", {})
    if not bundle.get("snapshot_available") or snapshot.get("synthetic") is not True:
        raise ValueError("整改任务需要带指纹的模拟运行快照。")
    if finding_id and not case_id:
        raise ValueError("指定发现时也需要病例编号。")
    version = snapshot["rule_version"]
    issues = []
    for archived in snapshot["cases"]:
        ident = archived["case_id"]
        if case_id and ident != case_id:
            continue
        matches = [finding for finding in archived["findings"] if not finding_id or finding["id"] == finding_id]
        if not matches:
            continue
        if version != VERSION or record_digest(get_case(ident)) != archived["record_digest"]:
            raise recheck.RecheckConflict("发现依附旧版病例或规则，请按当前原始样例重跑后建立任务。")
        issues.extend((archived,finding) for finding in matches)
    if not issues:
        raise ValueError("该快照范围没有可建立任务的发现。")
    return issues


def import_issues(conn, bundle, at, case_id=None, finding_id=None):
    created, existing = [], []
    picked = select_issues(bundle, case_id, finding_id)
    run_at = datetime.fromisoformat(bundle["snapshot"]["created_at"])
    for archived,finding in picked:
        version = archived["rule_version"]
        due = (run_at + timedelta(minutes=TARGET_MINUTES[finding["severity"]])).isoformat(timespec="milliseconds")
        identity = (archived["case_id"],finding["id"],archived["record_digest"],version)
        cursor = conn.execute("""
            INSERT INTO remediation_tasks(case_id,finding_id,record_digest,rule_version,rule_id,
              run_key,run_digest,department,title,severity,finding,finding_digest,status,revision,due_at,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'open',1,?,?,?)
            ON CONFLICT(case_id,finding_id,record_digest,rule_version) DO NOTHING
        """, (*identity, finding["rule_id"], bundle["run_key"], bundle["payload_digest"], archived["department"],
              finding["title"],finding["severity"],recheck.json_text(finding),recheck.digest(finding),due,at,at))
        if cursor.rowcount:
            ident = cursor.lastrowid
            conn.execute("""
                INSERT INTO remediation_events(task_id,revision,action,actor,to_state,note,at,request_key,request_digest)
                VALUES(?,1,'create',?,'open','',?,'initial',?)
            """, (ident,REVIEWER,at,recheck.digest(list(identity))))
            created.append(f"T-{ident}")
        else:
            row = conn.execute("""SELECT id FROM remediation_tasks WHERE case_id=? AND finding_id=? AND record_digest=?
                                   AND rule_version=?""",identity).fetchone()
            existing.append(f"T-{row['id']}")
    return {"created":created,"existing":existing,"run_key":bundle["run_key"]}


def lookup(conn,key):
    if not re.fullmatch(r"T-[1-9][0-9]{0,17}",key):
        raise KeyError(key)
    row = conn.execute("SELECT * FROM remediation_tasks WHERE id=?",(int(key[2:]),)).fetchone()
    if row is None:
        raise KeyError(key)
    return row


def proof_for(conn,task,key):
    if not isinstance(key,str) or not re.fullmatch(r"D-[1-9][0-9]{0,17}",key):
        raise ValueError("请选择同一病例的冻结复查档案。")
    archive = recheck.load(conn,key)
    comparison = archive["comparison"]
    if (comparison["case_id"] != task["case_id"] or comparison["rule_version"] != task["rule_version"]
            or comparison["baseline"]["record_digest"] != task["record_digest"] or task["rule_version"] != VERSION):
        raise recheck.RecheckConflict("复查档案与任务的病例指纹或规则版本不一致。")
    case = get_case(task["case_id"])
    candidate, _ = applicability.replay_source(case,archive)
    rule = applicability.RULE_BY_ID[task["rule_id"]]
    before = applicability.details(case,rule)
    after = applicability.details(candidate,rule)
    if before["state"] != "triggered":
        raise recheck.RecheckConflict("原始内容无法重现该发现，需重新核查来源。")
    raised = [row["rule_id"] for row in comparison["deltas"]
              if row["status"] == "introduced" and row["after"]["severity"] == "high"]
    return {"archive_key":key,"archive_digest":archive["payload_digest"],"after_digest":record_digest(candidate),
            "before":before,"after":after,"new_high":raised,"supports_close":after["state"] == "pass" and not raised}


def priority(row, now):
    created = datetime.fromisoformat(row["created_at"])
    remaining = floor((datetime.fromisoformat(row["due_at"])-now).total_seconds()/60)
    age = min(30, max(0, floor((now-created).total_seconds()/900)))
    if remaining < 0:
        due = 34 + min(45, -remaining // 15)
    else:
        due = 18 if remaining <= 30 else 8 if remaining <= 120 else 0
    lane = {"blocked":18,"review":12,"open":6,"processing":4,"assigned":0,"closed":0}[row["status"]]
    components = {"risk":RISK_SCORE[row["severity"]],"due":due,"age":age,"workflow":lane}
    return {"score":sum(components.values()) if row["status"] != "closed" else 0,
            "components":components,"remaining":remaining}


def estimated(row):
    finding = json.loads(row["finding"])
    return 10 + 3 * len(finding.get("evidence",[])) + WEIGHTS[row["severity"]] * 2


def summary(row, now):
    fields = ("case_id","finding_id","rule_id","record_digest","rule_version","run_key","run_digest",
              "department","title","severity","status","assignee","revision","due_at","created_at","updated_at","recheck_key")
    return {"key":f"T-{row['id']}",**{name:row[name] for name in fields},"priority":priority(row,now),
            "duration":estimated(row)}


def detail(conn, row, now):
    record = summary(row,now)
    finding = json.loads(row["finding"])
    if recheck.digest(finding) != row["finding_digest"]:
        raise recheck.RecheckConflict("任务证据的指纹发生变化，无法打开。")
    record["finding"] = finding
    record["finding_digest"] = row["finding_digest"]
    record["proof"] = json.loads(row["proof"]) if row["proof"] else None
    record["history"] = [dict(event) for event in conn.execute("""
        SELECT revision,action,actor,from_state,to_state,assignee,note,at,recheck_key
        FROM remediation_events WHERE task_id=? ORDER BY revision
    """,(row["id"],))]
    record["archives"] = [{"key":f"D-{item['id']}","at":item["at"],"edit_count":item["edit_count"]}
        for item in conn.execute("""SELECT id,at,edit_count FROM recheck_comparisons WHERE case_id=? AND rule_version=?
                                 ORDER BY id DESC LIMIT 30""",(row["case_id"],row["rule_version"]))]
    record["available_actions"] = [{"action":action,"actor":REVIEWER if action in REVIEW_ACTIONS else row["assignee"],
        "requires_note":action in NOTE_REQUIRED} for action,(origins,_) in TRANSITIONS.items() if row["status"] in origins]
    return record


def recheck_registrations(conn, archive_key):
    """Read only task events explicitly tied to this verified, frozen comparison."""
    archive = recheck.load(conn, archive_key)
    case_id = archive["comparison"]["case_id"]
    rows = conn.execute("""
        SELECT 'T-' || t.id AS task_key, t.rule_id, t.title, e.action, e.actor,
               e.note, e.at, e.revision
        FROM remediation_events e JOIN remediation_tasks t ON t.id = e.task_id
        WHERE e.recheck_key = ? AND t.case_id = ? AND e.action IN ('submit','close','return','reopen')
        ORDER BY e.id
    """, (archive_key, case_id))
    return {"archive_key":archive_key, "case_id":case_id, "events":[dict(row) for row in rows]}


def transition(conn,key,payload,now):
    supported = {"action","revision","request_key","actor","note","assignee","recheck_key"}
    if set(payload) - supported:
        raise ValueError("包含未知的任务操作字段。")
    action, rev, request_key, actor = (payload.get(field) for field in ("action","revision","request_key","actor"))
    note = payload.get("note","")
    if (not isinstance(action,str) or action not in TRANSITIONS or type(rev) is not int or rev < 1
            or not isinstance(request_key,str) or not re.fullmatch(r"[A-Za-z0-9-]{16,80}",request_key)
            or not isinstance(note,str) or len(note) > 300):
        raise ValueError("操作、版本、请求编号或备注格式无效。")
    note = note.strip()
    request_digest = recheck.digest({**payload,"note":note})
    task = lookup(conn,key)
    prior = conn.execute("SELECT revision,request_digest FROM remediation_events WHERE task_id=? AND request_key=?",
                         (task["id"],request_key)).fetchone()
    if prior:
        if prior["request_digest"] != request_digest:
            raise recheck.RecheckConflict("同一请求编号已用于另一项操作。")
        return {"replayed":True,"applied_revision":prior["revision"],"task":detail(conn,task,now)}
    if task["revision"] != rev:
        raise recheck.RecheckConflict("任务已由其他页面更新。已保留输入，请刷新后核对版本。")
    targets, next_state = TRANSITIONS[action]
    if task["status"] not in targets:
        raise recheck.RecheckConflict("当前状态不能执行该操作。")
    expected_actor = REVIEWER if action in REVIEW_ACTIONS else task["assignee"]
    if actor != expected_actor or expected_actor is None:
        raise ValueError("请使用该操作对应的本地演示席位。")
    if action in NOTE_REQUIRED and not note:
        raise ValueError("请记录阻塞、退回或重开的原因。")
    assignee = task["assignee"]
    archive = task["recheck_key"]
    proof = task["proof"]
    if action == "assign":
        assignee = payload.get("assignee")
        if not isinstance(assignee,str) or assignee not in LANES:
            raise ValueError("请选择整改席位。")
        if assignee == task["assignee"]:
            raise ValueError("该任务已分派到此席位。")
    if action == "submit":
        archive = payload.get("recheck_key")
        proof = recheck.json_text(proof_for(conn,task,archive))
    if action == "close":
        verified = proof_for(conn,task,archive)
        if not verified["supports_close"]:
            raise recheck.RecheckConflict("关闭需要仍可评估且未发现异常的复查证据，且本副本不能新增高风险。")
        proof = recheck.json_text(verified)
    previous_archive, previous_proof = archive,proof
    if action in {"return","reopen"}:
        archive = proof = None
    if action == "reopen":
        assignee = None
    at = now.isoformat(timespec="milliseconds")
    new_rev = rev+1
    changed = conn.execute("""UPDATE remediation_tasks SET status=?,assignee=?,revision=?,updated_at=?,recheck_key=?,proof=?
                           WHERE id=? AND revision=?""",(next_state,assignee,new_rev,at,archive,proof,task["id"],rev))
    if changed.rowcount != 1:
        raise recheck.RecheckConflict("任务版本已更新。")
    conn.execute("""
        INSERT INTO remediation_events(task_id,revision,action,actor,from_state,to_state,assignee,note,at,request_key,
                                      request_digest,recheck_key,proof)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
    """,(task["id"],new_rev,action,actor,task["status"],next_state,assignee,note,at,request_key,
         request_digest,previous_archive,previous_proof if action in {"submit","close","return","reopen"} else None))
    return {"replayed":False,"applied_revision":new_rev,"task":detail(conn,lookup(conn,key),now)}


def schedule(jobs, availability):
    """Exact two-lane scheduling for a bounded, all-available set of work."""
    if len(jobs) > MAX_PLAN:
        raise ValueError("一次至多为八项候选任务排程。")
    jobs = sorted(jobs,key=lambda row:row["key"])
    n = len(jobs)
    full = (1<<n)-1
    duration = [0]*(full+1)
    for mask in range(1,full+1):
        low = mask & -mask
        duration[mask] = duration[mask ^ low] + jobs[low.bit_length()-1]["duration"]
    fits = {}
    states = 0
    for lane in LANES:
        table = {0:(0,0,())}
        for mask in range(1,full+1):
            finish = availability[lane]+duration[mask]
            best = []
            for i,job in enumerate(jobs):
                bit = 1<<i
                if not mask & bit or job["assignee"] not in (None,lane) or mask ^ bit not in table:
                    continue
                late,flow,path = table[mask ^ bit]
                best.append((late+job["weight"]*max(0,finish-job["due"]),flow+job["weight"]*finish,(*path,job["key"])))
                states += 1
            if best:
                table[mask] = min(best)
        fits[lane] = table
    a,b = LANES
    choices = []
    for mask in range(full+1):
        if mask in fits[a] and full ^ mask in fits[b]:
            late_a,flow_a,path_a = fits[a][mask]
            late_b,flow_b,path_b = fits[b][full ^ mask]
            choices.append((late_a+late_b,flow_a+flow_b,path_a,path_b))
    late,flow,*paths = min(choices)
    by_key = {job["key"]:job for job in jobs}
    lines = []
    for lane,path in zip(LANES,paths):
        start = availability[lane]
        work = []
        for key in path:
            job = by_key[key]
            finish = start+job["duration"]
            work.append({"key":key,"start":start,"finish":finish,"tardy":max(0,finish-job["due"])})
            start = finish
        lines.append({"lane":lane,"occupied_minutes":availability[lane],"work":work})
    return {"objective":{"weighted_tardiness":late,"weighted_completion":flow},
            "lanes":lines,"tested_extensions":states,"count":n,"exact":True}


def queue(conn,now,status="",severity="",query="",limit=20,offset=0):
    if status not in ("",*STATE) or severity not in ("",*RISK_SCORE) or len(query) > 100:
        raise ValueError("任务筛选条件无效。")
    now = now.replace(second=0,microsecond=0)
    all_rows = [summary(row,now) for row in conn.execute("SELECT * FROM remediation_tasks")]
    tallies = Counter(row["status"] for row in all_rows)
    needle = query.strip().casefold()
    matching = [row for row in all_rows if (not status or row["status"] == status)
                and (not severity or row["severity"] == severity) and
                (not needle or needle in " ".join(row[key] for key in ("case_id","title","rule_id","key")).casefold())]
    matching.sort(key=lambda row:(row["status"]=="closed",-row["priority"]["score"],row["due_at"],row["key"]))
    available = {lane:sum(row["duration"] for row in all_rows if row["status"]=="processing" and row["assignee"]==lane)
                 for lane in LANES}
    eligible = [row for row in matching if row["status"] in {"open","assigned"}]
    jobs = [{"key":row["key"],"duration":row["duration"],"due":row["priority"]["remaining"],
             "weight":WEIGHTS[row["severity"]],"assignee":row["assignee"]} for row in eligible[:MAX_PLAN]]
    return {"schema":SCHEMA,"as_of":now.isoformat(timespec="minutes"),
            "states":{key:tallies[key] for key in STATE},"items":matching[offset:offset+limit],"total":len(matching),
            "offset":offset,"limit":limit,"lanes":LANES,"schedule":{**schedule(jobs,available),"eligible":len(eligible),
                "limit":MAX_PLAN,"inputs":jobs,"availability":available},
            "policy":{"target_minutes":TARGET_MINUTES,"risk_score":RISK_SCORE,"weights":WEIGHTS}}
