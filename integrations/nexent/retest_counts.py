"""Interpret an explicitly supplied anonymous transition table without calling the workbench."""

SCHEMA = "qc-intake-retest-summary.v1"
MAX_CASES = 24
MAX_RULES = 500
CASE_COUNT = {"type": "integer", "minimum": 0, "maximum": MAX_CASES}
CELL_COUNT = {"type": "integer", "minimum": 0, "maximum": MAX_CASES * MAX_RULES}
ROW = {"type": "array", "minItems": 4, "maxItems": 4, "items": CELL_COUNT}
FIELDS = {
    "schema": {"type": "string", "enum": [SCHEMA]},
    "paired_cases": CASE_COUNT,
    "rules_per_case": {"type": "integer", "minimum": 1, "maximum": MAX_RULES},
    "added_cases": CASE_COUNT,
    "removed_cases": CASE_COUNT,
    "matrix": {"type": "array", "minItems": 4, "maxItems": 4, "items": ROW},
}
PACKET = {"type": "object", "properties": FIELDS, "required": list(FIELDS), "additionalProperties": False}


def explain(packet):
    matrix = packet["matrix"]
    paired, rules = packet["paired_cases"], packet["rules_per_case"]
    added, removed = packet["added_cases"], packet["removed_cases"]
    if sum(map(sum, matrix)) != paired * rules or max(added, removed) + paired > MAX_CASES:
        raise ValueError("状态矩阵、配对病例数或规则数不一致，请从复测页重新导出。")
    # The row/column convention is triggered, pass, unassessable, not applicable.
    common = sum(sum(row[:2]) for row in matrix[:2])
    old_triggers, new_triggers = sum(matrix[0][:2]), matrix[0][0] + matrix[1][0]
    cleared, unseen, inapplicable = matrix[0][1:]
    newly_visible = matrix[2][0] + matrix[3][0]
    return {
        "scope": {"paired_cases": paired, "paired_rule_checks": paired * rules,
                  "added_cases": added, "removed_cases": removed},
        "transitions": {"verified_clear": cleared, "still_triggered": matrix[0][0],
                        "now_unassessable": unseen, "now_not_applicable": inapplicable,
                        "pass_to_triggered": matrix[1][0], "newly_evaluable_trigger": newly_visible},
        "common_evaluable": {"denominator": common, "before_triggered": old_triggers, "after_triggered": new_triggers,
                             "change_pp": round(100 * (new_triggers - old_triggers) / common, 2) if common else None},
        "review": [{"check": label, "count": count} for label, count in (
            ("核对触发后失去评估证据的项目", unseen), ("核对触发后改变适用条件的项目", inapplicable),
            ("复核从未见异常转为触发的项目", matrix[1][0]), ("检查恢复可评估后出现的规则发现", newly_visible),
        ) if count],
        "basis": "按操作员选择提交的匿名矩阵复算。只将已触发到未见异常计为可验证解决。新增和移出病例单列。",
    }
