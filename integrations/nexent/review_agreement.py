"""Interpret an operator-provided table of independent, pre-adjudication ratings."""

LABELS = ("证据支持", "仍需补证", "判定存疑", "暂不判断")
CELL = {"type": "integer", "minimum": 0, "maximum": 12}
ROW = {"type": "array", "minItems": 4, "maxItems": 4, "items": CELL}
PACKET = {
    "type": "object", "additionalProperties": False, "required": ["schema_version", "matrix"],
    "properties": {"schema_version": {"type": "string", "enum": ["clinical-review-agreement.v1"]},
                   "matrix": {**ROW, "items": ROW}},
}


def explain(packet):
    matrix = packet["matrix"]
    rows = [sum(row) for row in matrix]
    columns = [sum(column) for column in zip(*matrix)]
    n = sum(rows)
    if not 1 <= n <= 12:
        raise ValueError("每轮应有 1 至 12 份双方已提交的复核判断。")
    matches = sum(matrix[i][i] for i in range(4))
    chance_numerator = sum(a * b for a, b in zip(rows, columns))
    denominator = n * n - chance_numerator
    reason = "配对判断少于 5 项" if n < 5 else "两席均只使用同一标签" if not denominator else None
    kappa = None if reason else round((matches*n - chance_numerator) / denominator, 6)
    unresolved = [
        {"first": LABELS[i], "second": LABELS[j], "count": count}
        for i, row in enumerate(matrix) for j, count in enumerate(row) if i != j and count
    ]
    return {"paired": n, "agreed": matches, "disagreed": n-matches,
            "observed_agreement": round(matches/n, 6),
            "expected_agreement": round(chance_numerator/(n*n), 6),
            "cohen_kappa": kappa, "withheld_reason": reason,
            "either_uncertain": rows[-1]+columns[-1]-matrix[-1][-1],
            "disagreements": sorted(unresolved, key=lambda pair: -pair["count"]),
            "basis": "按仲裁前的双人独立标签复算。同批人工选择的虚构证据只用于演练，数值衡量两席的一致程度。"}
