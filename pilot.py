"""Re-run the published purchasing sample without reading the work database."""
from datetime import datetime, timezone

import engine
import recheck


REFERENCE_DIFFERENCES = {
    "C-ADM_CRS_SIDE": "introduced",
    "C-CRS_DSC_SIDE": "introduced",
    "C-PRC_DSC_SIDE": "disappeared",
    "F-ADM-CHIEF": "disappeared",
    "C-DX-TRACE": "evidence_changed",
}


def check_layer(benchmark, layer, label, expected):
    values = benchmark["layers"][layer]
    hits, extra, missed = (values[key] for key in ("tp", "fp", "fn"))
    cases = benchmark["cases"]
    negatives = benchmark["negative_controls"]
    return {
        "title": label + "与预置标注对照",
        "passed": (cases, negatives, hits, extra, missed) == (32, 5, expected, 0, 0),
        "detail": f"已标注 {hits + missed} 项，命中 {hits} 项，漏检 {missed} 项，额外触发 {extra} 项。",
        "evidence": (f"实测 {cases} 份合成病例，其中 {negatives} 份无预置缺陷。"
                     f"基准为 32 例、5 例无缺陷、此层 {expected} 项。规则版本 {benchmark['rule_version']}。"),
        "links": [],
    }


def check_revisions():
    original = engine.record_digest(engine.get_case("RX-001"))
    result = recheck.compare("RX-001", recheck.DEMO, original)
    counts = result["counts"]
    before, after = (result[key]["summary"]["total"] for key in ("baseline", "proposed"))
    rules = {item["rule_id"]: item["status"] for item in result["deltas"]}
    expected_counts = {"introduced": 2, "disappeared": 2, "evidence_changed": 1, "persisting": 0}
    matched = (before == after == 3 and counts == expected_counts and rules == REFERENCE_DIFFERENCES
               and len(result["deltas"]) == len(rules) and original == engine.record_digest(engine.get_case("RX-001")))
    return {
        "title": "核对同一病例整改前后的规则变化",
        "passed": matched,
        "detail": (f"RX-001 原始 {before} 项，副本 {after} 项。新增 {counts['introduced']}，"
                   f"不再触发 {counts['disappeared']}，证据变化 {counts['evidence_changed']}，持续触发 {counts['persisting']}。"),
        "evidence": "按规则编号逐项核对。预期前后各 3 项，新增和消失各 2 项，另有 1 项证据变化。",
        "links": [{"text": "打开 RX-001 复查底稿", "href": "/#recheck/RX-001"}],
    }


def report():
    benchmark = engine.evaluate()
    return {
        "product": "病案镜",
        "revision": "chart-pilot-1",
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "checks": [
            check_layer(benchmark, "form", "形式缺陷", 29),
            check_layer(benchmark, "content", "内涵缺陷", 25),
            check_revisions(),
        ],
    }
