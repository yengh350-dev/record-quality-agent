"""Read-only tools backed by the clinical project's synthetic case API."""
from urllib.parse import quote
from retest_counts import PACKET, explain
import review_agreement

SERVER_NAME = "record-quality-review"
DEFAULT_APP = "http://127.0.0.1:8012"
DEFAULT_PORT = 8112


def tool(name, description, fields, required):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object", "properties": fields, "required": required,
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


CASE = {"type": "string", "minLength": 1, "maxLength": 60, "pattern": r"[A-Za-z0-9_.:-]+"}
QUERY = {"type": "string", "minLength": 1, "maxLength": 120}
RUN = {"type": "string", "minLength": 3, "maxLength": 24, "pattern": r"[QL]-[0-9]+"}
TOOLS = {
    name: tool(name, description, fields, required)
    for name, description, fields, required in (
        ("list_synthetic_cases", "列出可用于质控演示的虚构病例及其编号。", {}, []),
        ("get_synthetic_case", "按编号读取项目已登记的虚构病例。", {"case_id": CASE}, ["case_id"]),
        ("preview_record_review", "按版本化规则预览虚构病历质控，返回证据和依据，不修改复核状态。",
         {"case_id": CASE}, ["case_id"]),
        ("search_quality_standards", "按关键词或规则编号查询质控知识库及可引用来源。",
         {"query": QUERY}, ["query"]),
        ("list_quality_runs", "按病例或任务类型检索已留痕的合成质控运行。",
         {"case_id": CASE, "kind": {"type": "string", "enum": ["single", "batch"]},
          "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, []),
        ("get_quality_run_evidence", "读取指定运行的版本、摘要及可选病例的快照证据。旧任务可能只有概要。",
         {"run_key": RUN, "case_id": CASE}, ["run_key"]),
        ("compare_training_repair_methods", "对固定模拟演练比较联合搜索与逐步贪心。仅返回统计，原文字段与具体试改方案需到网页核对。",
         {"case_id": {"type": "string", "enum": ["RX-900", "RX-901"]},
          "budget": {"type": "integer", "minimum": 1, "maximum": 4}}, ["case_id"]),
        ("summarize_rule_applicability", "汇总原始内置模拟病例的规则覆盖。区分已触发、未发现异常、无法评估及不适用。",
         {"layer": {"type": "string", "enum": ["form", "content"]}}, []),
        ("explain_paired_retest", "从操作者提交的匿名复测摘要复算解决数、证据缺口、新触发和配对分母。",
         {"packet": PACKET}, ["packet"]),
        ("explain_review_agreement", "复算双人独立复核的观察一致率、机会一致率、κ 和需仲裁的分歧。",
         {"packet": review_agreement.PACKET}, ["packet"]),
    )
}


def dispatch(name, args, request):
    if name == "explain_review_agreement":
        return review_agreement.explain(args["packet"])
    if name == "explain_paired_retest":
        return explain(args["packet"])
    if name == "list_synthetic_cases":
        return request("/api/cases")
    if name == "search_quality_standards":
        return request("/api/knowledge", {"q": args["query"]})
    if name == "summarize_rule_applicability":
        report = request("/api/applicability", {"layer": args["layer"]} if "layer" in args else {})
        counts = report["summary"]["baseline"]
        fields = ("triggered", "pass", "unassessable", "not_applicable", "total", "evaluable", "eligible",
                  "coverage", "trigger_rate")
        return {"synthetic": True, "rule_version": report["rule_version"], "schema": report["schema"],
                "case_count": len(report["cells"]), "rule_count": len(report["rules"]),
                "counts": {key: counts[key] for key in fields},
                "scope": "只含固定原始模拟病例的总体计数。复查档案、原文字段和单元格结果可在本机网页核对。"}
    if name == "compare_training_repair_methods":
        case_id = args["case_id"]
        if case_id not in ("RX-900", "RX-901"):
            raise ValueError("推演工具仅支持固定演练 RX-900 或 RX-901。")
        budget = args.get("budget", 2 if case_id == "RX-901" else 4)
        if type(budget) is not int or not 1 <= budget <= 4:
            raise ValueError("字段预算应为 1 至 4。")
        result = request("/api/planner/" + case_id, {"budget": budget})
        original, greedy, joint = (result[key] for key in ("baseline", "greedy", "joint"))
        counts = lambda item: {key: item["summary"][key] for key in ("high", "total")}
        search_keys = ("eligible", "candidates", "candidate_cap", "considered", "replayed", "incompatible", "complete")
        return {
            "case_id": case_id, "synthetic": True, "budget": budget, "rule_version": original["rule_version"],
            "baseline": counts(original), "greedy": {**counts(greedy), "edit_count": len(greedy["edits"])},
            "joint": {**counts(joint), "edit_count": joint["edits"], "strict_gain": joint["strict_gain"]},
            "search": {key: result["search"][key] for key in search_keys},
            "scope": "固定演练汇总。请在工作台核对具体字段、原文依据和试改方案。",
        }
    if name == "list_quality_runs":
        run_list = request("/api/runs", {"limit": 10, **args})
        allowed = ("run_key", "kind", "at", "rule_version", "case_count", "total", "high", "snapshot_available", "case_id")
        return {"runs": [{key: row.get(key) for key in allowed} for row in run_list["runs"]],
                "total": run_list["total"]}
    if name == "get_quality_run_evidence":
        run = request("/api/runs/" + quote(args["run_key"], safe=""))
        if not run["snapshot_available"]:
            present = ("run_key", "kind", "created_at", "rule_version", "case_id", "record_digest", "total")
            return {**{key: run.get(key) for key in present}, "snapshot_available": False,
                    "summary": "该旧记录只有汇总，不能用当前规则预览替代历史证据。"}
        snapshot = run["snapshot"]
        if snapshot.get("synthetic") is not True:
            raise ValueError("工具仅处理合成病例快照。")
        case_id = args.get("case_id", "").upper()
        result = {"run_key": run["run_key"], "snapshot_available": True, "kind": snapshot["kind"],
                  "created_at": snapshot["created_at"], "rule_version": snapshot["rule_version"],
                  "payload_digest": run["payload_digest"], "cases": []}
        for case in snapshot["cases"]:
            if case_id and case["case_id"] != case_id:
                continue
            item = {key: case[key] for key in ("case_id", "department", "summary", "record_digest")}
            if case_id:
                item["findings"] = [{key: finding.get(key) for key in
                                     ("id", "rule_id", "layer", "severity", "title", "source", "evidence")}
                                    for finding in case["findings"]]
            result["cases"].append(item)
        if case_id and not result["cases"]:
            raise ValueError("该运行没有指定病例。请先读取运行概要。")
        return result
    path = "/api/cases/" + quote(args["case_id"], safe="")
    if name == "preview_record_review":
        review = request(path + "/review", payload={"preview_only": True})
        # Health review prompts only need evidence generated by the rule engine.
        # Free-text operator notes belong in the local audit view.
        for finding in review["findings"]:
            finding.pop("disposition", None)
        return review
    return request(path)["case"]
