"""Deterministic two-layer review of shipped synthetic records."""
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import json
import re
import unicodedata

from rules import DOCS, FIELDS, RULES, SOURCE, VERSION

ROOT = Path(__file__).resolve().parent
CASES = {case["id"]: case for case in json.loads((ROOT / "data" / "cases.json").read_text(encoding="utf-8"))}
RULE_BY_ID = {rule["id"]: rule for rule in RULES}
SEVERITY = {"high": 0, "medium": 1, "low": 2}
LOCAL_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:[.,][0-9]{1,6})?)?"
)
CHANGE_REASON = re.compile(r"(?:^|,)\s*(?:本次)?(?:判断)?变更(?:缘由|原因)\s*[:为是]\s*(.*)")
REASON_PLACEHOLDER = re.compile(
    r"(?:无(?:记录|说明|理由)?|暂无|空白|不详|未知|不适用|待(?:补充|填写?|确认|核实)|"
    r"(?:尚|暂)?未(?:记录|填写|说明|提供))(?:\s*,.*)?"
)


def get_case(case_id):
    """Retrieve a known synthetic record or raise KeyError."""
    return CASES[case_id]


def value_at(case, path):
    doc, _, key = path.partition(".")
    section = case.get("meta") if doc == "meta" else case.get("docs", {}).get(doc)
    return (section or {}).get(key) if key else section


def is_blank(value):
    return value is None or value == "" or (isinstance(value, str) and not value.strip())


def date(value):
    if not isinstance(value, str) or not LOCAL_TIMESTAMP.fullmatch(value):
        return None
    whole, separator, fraction = value.replace(",", ".").partition(".")
    if separator:
        value = f"{whole}.{fraction.ljust(6, '0')}"
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).strip().casefold().split())


def has_change_reason(value):
    if not isinstance(value, str):
        return False
    for clause in re.split(r"[。.;!?\r\n]", unicodedata.normalize("NFKC", value)):
        # Preserve the affirmative declaration used in the original synthetic records.
        if re.fullmatch(r"\s*已记录(?:判断)?变更(?:缘由|原因)\s*", clause):
            return True
        match = CHANGE_REASON.search(clause)
        if match:
            detail = match[1].strip(" .,:")
            if detail and not REASON_PLACEHOLDER.fullmatch(detail):
                return True
    return False


def test_condition(case, rule):
    targets = rule["targets"]
    values = [value_at(case, target) for target in targets]
    first = values[0]
    op = rule["op"]
    opt = rule["params"]

    if op == "document":
        return not first
    if op == "required":
        return isinstance(value_at(case, targets[0].split(".")[0]), dict) and is_blank(first)
    if op == "date_format":
        return not is_blank(first) and date(first) is None
    if op == "pattern":
        return not is_blank(first) and re.fullmatch(opt["pattern"], str(first)) is None
    if op == "number_range":
        if is_blank(first):
            return False
        try:
            parsed = Decimal(str(first))
        except (InvalidOperation, ValueError):
            return True
        if not parsed.is_finite() or not opt["floor"] <= parsed <= opt["ceil"]:
            return True
        return opt["integer"] and parsed != parsed.to_integral_value()
    if op == "conditional_empty":
        return is_blank(first) and not is_blank(values[1])
    if op == "declared_missing":
        return first == opt["value"] and not values[1]
    if op == "change_unexplained":
        return not (is_blank(first) or is_blank(values[1])) and (
            normalized(first) != normalized(values[1]) and not has_change_reason(values[2])
        )
    if any(is_blank(value) for value in values):
        return False
    if op in {"earlier", "deadline", "time_mismatch"}:
        left, right = (date(value) for value in values)
        if left is None or right is None:
            return False
        if op == "time_mismatch":
            return left != right
        delta = (left - right).total_seconds()
        return delta < 0 if op == "earlier" else delta > opt["hours"] * 3600
    if op == "mismatch":
        if "match" in opt:
            sides = [value_at(case, key) for key in opt["match"]]
            if any(is_blank(value) for value in sides) or normalized(sides[0]) != normalized(sides[1]):
                return False
        return normalized(first) != normalized(values[1])
    raise ValueError("unknown rule operation: " + op)


def evidence(case, path):
    doc, _, key = path.partition(".")
    value = value_at(case, path)
    missing = is_blank(value) if key else not value
    excerpt = "该字段未填写" if missing and key else "未发现该文书" if missing else str(value)
    return {
        "path": path, "document_id": doc, "document": DOCS[doc], "field_id": key,
        "field": FIELDS.get(key, key) if key else DOCS[doc], "excerpt": excerpt, "missing": missing,
        "start": None if missing else 0, "end": None if missing else len(excerpt),
    }


def record_digest(case):
    encoded = json.dumps(case, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return sha256(encoded).hexdigest()


def analyze_case(case):
    """Review one contract-conforming record. Does not modify the case or any database."""
    if case.get("synthetic") is not True:
        raise ValueError("仅支持模拟病历")
    started = perf_counter()
    findings = []
    for rule in RULES:
        if not test_condition(case, rule):
            continue
        anchors = [evidence(case, path) for path in rule["targets"]]
        if rule["op"] == "change_unexplained":
            anchors = [anchors[2], *anchors[:2]]
        findings.append({
            "id": f"{case['id']}:{rule['id']}",
            "rule_id": rule["id"], "layer": rule["layer"], "title": rule["title"],
            "severity": rule["severity"], "evidence": anchors, "source": rule["source"],
            "source_id": rule["source_id"], "advice": rule["advice"],
        })
    findings.sort(key=lambda row: (SEVERITY[row["severity"]], row["layer"], row["rule_id"]))
    layers = Counter(row["layer"] for row in findings)
    counts = Counter(row["severity"] for row in findings)
    return {
        "case_id": case["id"], "rule_version": VERSION, "record_digest": record_digest(case),
        "findings": findings, "summary": {
            "total": len(findings), "form": layers["form"], "content": layers["content"],
            "high": counts["high"], "medium": counts["medium"], "low": counts["low"],
        },
        "elapsed_ms": round((perf_counter() - started) * 1000, 3),
    }


def search_rules(query="", layer=""):
    needle = normalized(query)
    return [
        rule for rule in RULES if (not layer or rule["layer"] == layer) and (
            not needle or needle in normalized(" ".join([
                rule["id"], rule["title"], rule["source"]["title"], rule["source"]["clause"], rule["advice"],
            ]))
        )
    ]


def evaluate():
    from statistics import mean

    gold = json.loads((ROOT / "data" / "golden.json").read_text(encoding="utf-8"))
    matrix = {layer: Counter() for layer in ("form", "content")}
    location, citation, all_hits, reviewed = 0, 0, 0, 0
    outputs = []
    for case_id, expected in gold.items():
        review = analyze_case(get_case(case_id))
        outputs.append(review)
        found = {item["rule_id"]: item for item in review["findings"]}
        for ident in expected.keys() | found.keys():
            bucket = matrix[RULE_BY_ID[ident]["layer"]]
            if ident in found and ident in expected:
                bucket["tp"] += 1
                all_hits += 1
                location += int(found[ident]["evidence"][0]["path"] == expected[ident])
            elif ident in found:
                bucket["fp"] += 1
            else:
                bucket["fn"] += 1
        for item in found.values():
            reviewed += 1
            citation += int(SOURCE.get(item["source_id"]) == item["source"] and
                            RULE_BY_ID[item["rule_id"]]["source_id"] == item["source_id"])

    def fraction(top, bottom):
        return round(top / bottom, 4) if bottom else None

    layers = {
        name: {"tp": data["tp"], "fp": data["fp"], "fn": data["fn"],
               "recall": fraction(data["tp"], data["tp"] + data["fn"]),
               "false_discovery": fraction(data["fp"], data["tp"] + data["fp"])}
        for name, data in matrix.items()
    }
    return {
        "dataset": "合成病历基准 v1", "gold": "独立编写的缺陷与主锚点标注",
        "scope": "封闭合成评测，依据指标仅核对规则与来源映射",
        "cases": len(gold), "negative_controls": sum(not expected for expected in gold.values()),
        "findings": reviewed, "match_count": all_hits,
        "layers": layers, "location": fraction(location, all_hits), "citation_mapping": fraction(citation, reviewed),
        "elapsed_ms_mean": round(mean(result["elapsed_ms"] for result in outputs), 3),
        "elapsed_ms_total": round(sum(result["elapsed_ms"] for result in outputs), 3),
        "rule_count": len(RULES), "rule_version": VERSION,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, ensure_ascii=False))
