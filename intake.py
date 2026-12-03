"""Local, synthetic-only case intake and immutable rule reports."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

import applicability
from engine import analyze_case, date, is_blank, value_at
from rules import DOCS, FIELDS, RULES, VERSION

SCHEMA = "record-quality/intake.v1"
REPORT_SCHEMA = "record-quality/intake-report.v1"
OBSERVATION_SCHEMA = "record-quality/intake-observations.v1"
CONNECTOR = "1.0.0"
MAX_BYTES = 96 * 1024
MAX_CASES = 24
MAX_FIELD = 600
OUTER_LIMIT = 640 * 1024
CASE_ID = re.compile(r"SYN-[A-Z][A-Z0-9]{2,11}")
ARCHIVE_ID = re.compile(r"I-([1-9][0-9]{0,17})")
STAFF = re.compile(r"(?:模拟医师 [A-Z]|模拟检验员(?: [A-Z])?|STAFF-[A-Z][A-Z0-9]{1,7})")
IDENTIFIER = re.compile(
    r"(?i)(?:[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}|(?<![0-9])1[3-9][0-9]{9}(?![0-9])|"
    r"(?<![0-9])[0-9]{17}[0-9X](?![0-9])|(?:https?://|www\.)|"
    r"(?:真[实實]姓名|姓名|手機號|手机号|联系电话|身份证号?|住院号|病案号|就诊卡号|住址|详细地址)\s*[:=])"
)
FIELD_KEYS = {
    "meta": "dept ward age sex admit_at discharge_at",
    "admission": "age allergy breath chief clinician created_at diagnosis family illness onset_at past personal physical pressure pulse sex side specialty surgery_history temperature tests",
    "course": "allergy clinician created_at diagnosis differential features plan reference result_unit result_value side test",
    "procedure": "clinician complication consent_at created_at ended_at performed planned side started_at",
    "lab": "recorded_by report_at result_unit result_value sample_at specimen test",
    "discharge": "actual_discharge allergy clinician created_at diagnosis hospital_course instructions operation_performed procedure_performed procedure_side reason review_plan side status",
}
FIELD_KEYS = {doc: tuple(keys.split()) for doc, keys in FIELD_KEYS.items()}
KINDS = {"age": "age", "actual_discharge": "time", "clinician": "alias", "recorded_by": "alias"}
KIND_LABELS = {"age": "整数或文本", "time": "本地时间文本", "alias": "虚构署名", "text": "文本"}
GROUPS = ("mapped", "absent", "null", "blank", "format")


class IntakeConflict(ValueError):
    """Preview or stored archive no longer matches its pinned digest."""


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def kind(key):
    return "time" if key.endswith("_at") else KINDS.get(key, "text")


def contract():
    return {
        "schema": SCHEMA, "connector_version": CONNECTOR,
        "limits": {"bytes": MAX_BYTES, "cases": MAX_CASES, "field_chars": MAX_FIELD},
        "groups": [
            {"id": doc, "label": DOCS[doc],
             "fields": [{"key": key, "label": FIELDS[key], "type": KIND_LABELS[kind(key)]} for key in keys]}
            for doc, keys in FIELD_KEYS.items()
        ],
    }


def example(followup=False):
    path = Path(__file__).resolve().parent / "data" / ("intake-followup.json" if followup else "intake-example.json")
    return json.loads(path.read_text(encoding="utf-8"))


def decode(raw, limit=MAX_BYTES):
    def no_duplicates(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError("JSON 存在重复键。请修正后重试。")
            values[key] = value
        return values

    def no_constant(_value):
        raise ValueError("JSON 的数字必须为有限值。请修正后重试。")

    if not isinstance(raw, str):
        raise ValueError("请提交 UTF-8 JSON 文本。")
    try:
        length = len(raw.encode("utf-8"))
    except UnicodeError:
        raise ValueError("JSON 中含有无效的 Unicode 字符。") from None
    if not length or length > limit:
        raise ValueError(f"请提交不超过 {limit // 1024} KiB 的 UTF-8 JSON。")
    try:
        return json.loads(raw.removeprefix("\ufeff"), object_pairs_hook=no_duplicates, parse_constant=no_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 无法解析（第 {exc.lineno} 行，第 {exc.colno} 列）。") from None
    except RecursionError:
        raise ValueError("JSON 嵌套过深。") from None


def issue(path, code, label):
    return {"path": path, "code": code, "label": label}


def unknown_keys(data, allowed, path, errors):
    count = len(data.keys() - set(allowed))
    if count:
        errors.append(issue(path, "unsupported_field", f"含 {count} 个未允许的字段。请按字段表移除。"))


def check_format(key, value):
    field_kind = kind(key)
    if field_kind == "time" and date(value) is None:
        return "本地日期时间无法解析。请检查时分、日期及是否附带时区。"
    if field_kind == "age" and not applicability.is_age(value):
        return "年龄无法作为 0–130 的整数进行比较。"
    if key == "pressure" and not re.fullmatch(r"[0-9]{2,3}/[0-9]{2,3}", value):
        return "字段应采用类似 118/76 的模拟书写格式。"
    if key == "operation_performed" and value not in {"是", "否"}:
        return "操作状态使用“是”或“否”；此值无法判定前提。"
    return ""


def check_section(values, doc, path, errors):
    unknown_keys(values, FIELD_KEYS[doc], path, errors)
    fields = []
    for key in FIELD_KEYS[doc]:
        value = values.get(key)
        field_path = f"{doc}.{key}"
        source = f"{path}.{key}"
        message = ""
        if key not in values:
            state = "absent"
        elif value is None:
            state = "null"
        elif type(value) not in ((int, str) if kind(key) == "age" else (str,)):
            errors.append(issue(source, "wrong_type", f"此字段需要{KIND_LABELS[kind(key)]}，也可显式置为 null。"))
            continue
        elif type(value) is int and not -9999 <= value <= 9999:
            errors.append(issue(source, "age_bounds", "年龄数值超过接入范围，请核对是否混入其他编号。"))
            continue
        elif isinstance(value, str) and len(value) > MAX_FIELD:
            errors.append(issue(source, "value_too_long", f"字段长度超过 {MAX_FIELD} 字符。"))
            continue
        elif isinstance(value, str) and (any(unicodedata.category(ch) in {"Cs", "Cf", "Cc"} and ch not in "\r\n\t" for ch in value)
                                         or IDENTIFIER.search(unicodedata.normalize("NFKC", value))):
            errors.append(issue(source, "unsafe_value", "疑似含身份或联系方式、链接、或不受支持的字符。请替换为虚构示例。"))
            continue
        elif is_blank(value):
            state = "blank"
        elif kind(key) == "alias" and not STAFF.fullmatch(value):
            errors.append(issue(source, "alias_required", "请使用已约定的虚构署名，例如模拟医师 A。"))
            continue
        else:
            message = check_format(key, value)
            state = "format" if message else "mapped"
        fields.append({"path": field_path, "label": FIELDS[key], "state": state, "message": message})
    return fields


def validate_case(row, index):
    path = f"cases[{index}]"
    errors = []
    if not isinstance(row, dict):
        return "", None, [], [issue(path, "wrong_type", "病例条目需要 JSON 对象。")]
    unknown_keys(row, ("id", "meta", "docs"), path, errors)
    ident = row.get("id")
    if not isinstance(ident, str) or not CASE_ID.fullmatch(ident):
        errors.append(issue(path + ".id", "invalid_id", "请使用虚构编号，例如 SYN-A001。"))
        ident = ""
    meta, sections = row.get("meta"), row.get("docs")
    groups = []
    if not isinstance(meta, dict):
        errors.append(issue(path + ".meta", "wrong_type", "入出院事件需要 JSON 对象，可用空对象表示无字段。"))
    else:
        groups.append({"id": "meta", "label": DOCS["meta"], "present": bool(meta),
                       "fields": check_section(meta, "meta", path + ".meta", errors)})
    if not isinstance(sections, dict):
        errors.append(issue(path + ".docs", "wrong_type", "文书集合需要 JSON 对象，可用空对象表示无文书。"))
    else:
        unknown_keys(sections, set(FIELD_KEYS) - {"meta"}, path + ".docs", errors)
        for doc in FIELD_KEYS:
            if doc == "meta":
                continue
            values = sections.get(doc, {})
            source = f"{path}.docs.{doc}"
            if not isinstance(values, dict):
                errors.append(issue(source, "wrong_type", "已提供的文书需要 JSON 对象。未附的文书请省略。"))
                continue
            groups.append({"id": doc, "label": DOCS[doc], "present": bool(values),
                           "fields": check_section(values, doc, source, errors)})
    case = {"id": ident, "synthetic": True, "meta": meta, "docs": sections} if not errors else None
    return ident, case, groups, errors


def observation_anchors(case, groups, paths):
    field_states = {row["path"]: row["state"] for group in groups for row in group["fields"]}
    anchors = {}
    for path in sorted(paths):
        doc, _, key = path.partition(".")
        value = value_at(case, path)
        if not key:
            state = "document_present" if value else "document_absent"
            label = DOCS[doc]
            excerpt = ""
            value_hash = None
        else:
            state = field_states[path]
            label = FIELDS[key]
            excerpt = str(value)[:120] if not is_blank(value) else ""
            value_hash = digest(value) if state != "absent" else None
        anchors[path] = {"label": label, "document": DOCS[doc], "state": state,
                         "digest": value_hash, "excerpt": excerpt,
                         "truncated": bool(key and not is_blank(value) and len(str(value)) > 120)}
    return anchors


def observation_rules():
    return [{**{key: rule[key] for key in ("id", "layer", "severity", "title", "targets")},
             "guards": rule["params"].get("match", [])} for rule in RULES]


def check_case(case, groups, observed_rules):
    review = analyze_case(case)
    states = Counter()
    reasons = Counter()
    blockers = defaultdict(set)
    ledger = {}
    anchor_paths = set(DOCS)
    for rule, observed in zip(RULES, observed_rules):
        state, reason, paths = applicability.classify(case, rule)
        ledger[rule["id"]] = [state, reason, list(paths)]
        anchor_paths.update([*observed["targets"], *observed["guards"], *paths])
        states[state] += 1
        if state == "unassessable":
            reasons[reason] += 1
            for path in paths:
                blockers[(path, reason)].add(rule["id"])
    counts = Counter(field["state"] for group in groups for field in group["fields"])
    missing = counts["absent"] + counts["null"] + counts["blank"]
    high = review["summary"]["high"]
    # Keep field gaps and downstream impact visible instead of hiding them in a weighted score.
    priority = {"high": high, "format": counts["format"], "unassessable": states["unassessable"],
                "missing": missing, "findings": review["summary"]["total"]}
    return {
        "id": case["id"], "record_digest": review["record_digest"],
        "documents": groups, "mapping": {key: counts[key] for key in GROUPS},
        "findings": review["findings"], "summary": review["summary"], "coverage": applicability.metrics(states),
        "unknown_reasons": dict(reasons),
        "blockers": [{"path": path, "reason": reason, "rules": sorted(rules)}
                     for (path, reason), rules in sorted(blockers.items())],
        "priority": priority,
        "observations": {"anchors": observation_anchors(case, groups, anchor_paths), "rules": ledger},
    }


def sort_priority(row):
    priority = row["priority"]
    return tuple(-priority[key] for key in ("high", "format", "unassessable", "missing", "findings")) + (row["id"],)


def batch_blockers(cases):
    rows = defaultdict(lambda: {"cases": set(), "checks": set()})
    for case in cases:
        for blocker in case["blockers"]:
            entry = rows[blocker["path"], blocker["reason"]]
            entry["cases"].add(case["id"])
            entry["checks"].update((case["id"], rule) for rule in blocker["rules"])
    output = [{"path": path, "reason": reason, "label": applicability.REASONS[reason],
               "case_ids": sorted(row["cases"]), "blocked_checks": len(row["checks"])}
              for (path, reason), row in rows.items()]
    return sorted(output, key=lambda row: (-row["blocked_checks"], -len(row["case_ids"]), row["path"], row["reason"]))


def preview(payload):
    if payload.get("synthetic_only") is not True:
        raise ValueError("请确认数据全部为虚构教学样例。")
    bundle = decode(payload.get("bundle_json"))
    if not isinstance(bundle, dict) or bundle.get("schema") != SCHEMA or bundle.get("synthetic") is not True:
        raise ValueError("顶层需要 schema 为 record-quality/intake.v1，且 synthetic 明确为 true。")
    if bundle.keys() - {"schema", "synthetic", "cases"}:
        raise ValueError("顶层含未允许的字段；仅支持 schema、synthetic、cases。")
    entries = bundle.get("cases")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_CASES:
        raise ValueError(f"cases 需要包含 1–{MAX_CASES} 个虚构病例的数组。")
    validated = [validate_case(row, idx) for idx, row in enumerate(entries)]
    ids = Counter(ident for ident, *_ in validated if ident)
    accepted = []
    accepted_input = []
    rejected = []
    observed = observation_rules()
    for idx, (ident, case, groups, errors) in enumerate(validated):
        if ident and ids[ident] > 1:
            errors.append(issue(f"cases[{idx}].id", "duplicate_id", "批次内虚构编号重复。"))
        if errors:
            rejected.append({"row": idx + 1, "id": ident, "issues": errors})
        else:
            accepted.append(check_case(case, groups, observed))
            accepted_input.append(case)
    accepted.sort(key=sort_priority)
    state_counts = Counter()
    mapping_counts = Counter()
    for row in accepted:
        state_counts.update({state: row["coverage"][state] for state in applicability.STATES})
        mapping_counts.update(row["mapping"])
    eligible = not rejected
    report = {
        "schema": REPORT_SCHEMA, "input_schema": SCHEMA, "connector_version": CONNECTOR,
        "observation_schema": OBSERVATION_SCHEMA, "observation_rules": observed,
        "rule_version": VERSION, "rule_digest": digest(RULES), "synthetic_only": True,
        "input_digest": digest(sorted(accepted_input, key=lambda row: row["id"])) if eligible else None,
        "archive_eligible": eligible, "submitted": len(entries), "rejected": rejected,
        "coverage": applicability.metrics(state_counts), "mapping": {key: mapping_counts[key] for key in GROUPS},
        "high": sum(row["summary"]["high"] for row in accepted), "triage": batch_blockers(accepted),
        "cases": accepted,
    }
    return {**report, "report_digest": digest(report) if eligible else None}


def ensure_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS intake_archives (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            connector_version TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            case_count INTEGER NOT NULL,
            high INTEGER NOT NULL,
            report_digest TEXT NOT NULL UNIQUE,
            report TEXT NOT NULL,
            observation_schema TEXT
        )
    """)
    if "observation_schema" not in {column["name"] for column in conn.execute("PRAGMA table_info(intake_archives)")}:
        conn.execute("ALTER TABLE intake_archives ADD COLUMN observation_schema TEXT")


def history(conn):
    return [
        {"key": f"I-{row['id']}", "comparable": row["observation_schema"] == OBSERVATION_SCHEMA,
         **{key: row[key] for key in
         ("at", "connector_version", "rule_version", "case_count", "high", "report_digest")}}
        for row in conn.execute("""
            SELECT id, at, connector_version, rule_version, case_count, high, report_digest, observation_schema
            FROM intake_archives ORDER BY id DESC LIMIT 30
        """)
    ]


def save(conn, payload, at):
    report = preview(payload)
    if not report["archive_eligible"]:
        raise IntakeConflict("批次含结构或身份约束错误，无法归档。请修正后重新预检。")
    if payload.get("report_digest") != report["report_digest"]:
        raise IntakeConflict("数据或规则与预检指纹不一致，请重新预检。")
    fingerprint = report["report_digest"]
    cursor = conn.execute("""
        INSERT INTO intake_archives (at, connector_version, rule_version, case_count, high, report_digest, report, observation_schema)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(report_digest) DO NOTHING
    """, (at, CONNECTOR, VERSION, len(report["cases"]), report["high"], fingerprint, canonical(report), OBSERVATION_SCHEMA))
    created = cursor.rowcount == 1
    row = conn.execute("SELECT id FROM intake_archives WHERE report_digest = ?", (fingerprint,)).fetchone()
    return load(conn, f"I-{row['id']}"), created


def load(conn, key):
    match = ARCHIVE_ID.fullmatch(key)
    if not match:
        raise KeyError(key)
    row = conn.execute("SELECT * FROM intake_archives WHERE id = ?", (int(match[1]),)).fetchone()
    if row is None:
        raise KeyError(key)
    try:
        report = json.loads(row["report"])
        stored = report.pop("report_digest")
        intact = stored == row["report_digest"] == digest(report)
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeError):
        intact = False
    if not intact:
        raise IntakeConflict("归档报告与保存时的指纹不一致。")
    return {"key": key, "at": row["at"], "report": {**report, "report_digest": stored}}
