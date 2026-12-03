"""Exercise the real project through MCP, optionally followed by Nexent SSE."""

import argparse
from contextlib import ExitStack
from functools import partial
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
from secrets import token_urlsafe
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import urllib.error
import urllib.request

from tools import DEFAULT_PORT, SERVER_NAME, TOOLS

PROTOCOL = "2025-11-25"
BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def rpc(url, method, params=None, call_id=1, *, token=None):
    message = {"jsonrpc": "2.0", "method": method}
    if call_id is not None:
        message["id"] = call_id
    if params is not None:
        message["params"] = params
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": PROTOCOL,
    }
    if token is None:
        token = os.environ.get("NEXENT_MCP_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token

    request = urllib.request.Request(url, json.dumps(message).encode(), headers)
    with OPENER.open(request, timeout=60) as response:
        if call_id is None:
            if response.status != 202:
                raise RuntimeError("MCP notification did not return HTTP 202")
            return None
        payload = json.load(response)
    if "error" in payload:
        raise RuntimeError(payload["error"]["message"])
    if payload.get("jsonrpc") != "2.0" or payload.get("id") != call_id:
        raise RuntimeError("Invalid MCP JSON-RPC response")
    return payload["result"]


def call(url, name, arguments=None, *, token=None):
    response = rpc(url, "tools/call", {"name": name, "arguments": arguments or {}}, token=token)
    content = response["content"][0]["text"]
    if response.get("isError"):
        raise RuntimeError(f"{name} failed: {content}")
    value = json.loads(content)
    if "structuredContent" in response and response["structuredContent"] != value:
        raise RuntimeError(f"{name} response representations differ")
    return value


def check_candidate():
    bundle = json.loads((BASE / "agent.import-candidate.json").read_text(encoding="utf-8"))
    agent_id = bundle["agent_id"]
    node = bundle["agent_info"][str(agent_id)]
    expected = {"agent_id", "name", "description", "max_steps", "provide_run_summary", "enabled", "tools", "managed_agents"}
    if expected - node.keys() or agent_id != node["agent_id"] or not isinstance(bundle["mcp_info"], list):
        raise RuntimeError("Import candidate is missing required v2.8.3 fields")
    if node["prompt"] != (BASE / "system-prompt.md").read_text(encoding="utf-8"):
        raise RuntimeError("Import candidate prompt differs from reviewed system prompt")
    return node


def find_case_id(body):
    if isinstance(body, list) and body:
        case = body[0]
        if isinstance(case, dict):
            return case.get("id") or case.get("case_id")
    if isinstance(body, dict):
        for key in ("items", "cases", "data"):
            if key in body:
                found = find_case_id(body[key])
                if found:
                    return found
    return None


def validate_workflow(args, token=None):
    send = partial(rpc, args.mcp_url, token=token)
    tool = partial(call, args.mcp_url, token=token)
    initialized = send("initialize", {
        "protocolVersion": PROTOCOL, "capabilities": {},
        "clientInfo": {"name": "project-smoke", "version": "1.0.0"},
    })
    if initialized["protocolVersion"] != PROTOCOL or initialized["serverInfo"]["name"] != SERVER_NAME:
        raise RuntimeError("Unexpected MCP version or server identity")
    send("notifications/initialized", call_id=None)
    names = {item["name"] for item in send("tools/list")["tools"]}
    if names != TOOLS.keys():
        raise RuntimeError("Tool discovery did not match the project contract")
    print(f"PASS MCP initialization and discovery ({len(names)} tools)")
    packet = {"schema": "qc-intake-retest-summary.v1", "paired_cases": 3, "rules_per_case": 98,
              "added_cases": 1, "removed_cases": 1,
              "matrix": [[6,1,1,1], [2,248,1,0], [0,0,25,0], [0,0,0,9]]}
    explanation = tool("explain_paired_retest", {"packet": packet})
    if (explanation["transitions"]["verified_clear"] != 1 or explanation["common_evaluable"]["denominator"] != 257
            or explanation["transitions"]["now_unassessable"] != 1):
        raise RuntimeError("Paired interpretation failed its count or denominator control")
    for invalid in ({**packet,"paired_cases":4}, {**packet,"cases":["SYN-LOCAL"]}):
        denied = send("tools/call", {"name":"explain_paired_retest","arguments":{"packet":invalid}})
        if denied.get("isError") is not True or "structuredContent" in denied:
            raise RuntimeError("Paired summary accepted an inconsistent or extra identifying field")
    print("PASS anonymous paired retest handoff validates denominators and rejects extra fields")

    votes = {"schema_version": "clinical-review-agreement.v1",
             "matrix": [[3,0,0,0], [0,1,0,0], [0,1,0,0], [0,1,1,0]]}
    result = tool("explain_review_agreement", {"packet": votes})
    assert (result["agreed"], result["disagreed"], result["either_uncertain"]) == (4,3,2)
    assert result["cohen_kappa"] == round(5/12, 6)
    assert tool("explain_review_agreement", {"packet": {**votes,"matrix": [[6,0,0,0]]+[[0]*4]*3}})["cohen_kappa"] is None
    assert tool("explain_review_agreement", {"packet": {**votes,"matrix": [[0,1,0,0], [1,0,0,0]]+[[0]*4]*2}})["cohen_kappa"] is None
    for invalid in ({**votes, "session": "local"}, {**votes, "matrix": [[0]*4]*4}, {**votes,"matrix": [[1]*4]*4}):
        assert send("tools/call", {"name": "explain_review_agreement","arguments": {"packet": invalid}})["isError"]
    print("PASS blind agreement interpreter checks chance correction, small/degenerate samples and input scope")

    if SERVER_NAME == "record-quality-review":
        cases = tool("list_synthetic_cases")
        case_id = args.case_id or find_case_id(cases)
        if not case_id:
            raise RuntimeError("Could not determine a case ID; provide --case-id")
        tool("get_synthetic_case", {"case_id": case_id})
        report = tool("preview_record_review", {"case_id": case_id})
        tool("search_quality_standards", {"query": "病历"})
        if not isinstance(report, dict):
            raise RuntimeError("Review did not produce a result object")
        history = tool("list_quality_runs", {"case_id": case_id, "limit": 1})
        if history["runs"]:
            item = history["runs"][0]
            evidence = tool("get_quality_run_evidence", {"run_key": item["run_key"]})
            if evidence["snapshot_available"] != bool(item["snapshot_available"]):
                raise RuntimeError("Run history and snapshot availability disagree")
        planning = tool("compare_training_repair_methods", {"case_id": "RX-901", "budget": 2})
        if (planning["greedy"]["high"] != 1 or planning["joint"]["high"] != 0
                or planning["search"]["replayed"] != 5
                or set(planning) != {"case_id", "synthetic", "budget", "rule_version", "baseline",
                                     "greedy", "joint", "search", "scope"}
                or set(planning["joint"]) != {"high", "total", "edit_count", "strict_gain"}):
            raise RuntimeError("Planner summary or data boundary differs from its contract")
        denied = send("tools/call", {"name": "compare_training_repair_methods", "arguments": {"case_id": case_id}})
        if denied.get("isError") is not True or "structuredContent" in denied:
            raise RuntimeError("Planner accepted a non-training ID")
        coverage = tool("summarize_rule_applicability")
        if (set(coverage) != {"synthetic", "rule_version", "schema", "case_count", "rule_count", "counts", "scope"}
                or coverage["case_count"] != 32 or coverage["rule_count"] != 98
                or coverage["counts"]["evaluable"] != 3047 or coverage["counts"]["unassessable"] != 36):
            raise RuntimeError("Coverage tool aggregate contract differs")
        denied_coverage = send("tools/call", {
            "name": "summarize_rule_applicability", "arguments": {"archives": "D-1"},
        })
        if denied_coverage.get("isError") is not True or "structuredContent" in denied_coverage:
            raise RuntimeError("Coverage accepted an archive-bearing argument")
        print("PASS four-state coverage aggregates for built-in cases with no archive scope")
        print("PASS fixed training planner summary with evidence and drafts confined to web workspace")
        print(f"PASS fictional preview, knowledge retrieval and history tools ({case_id})")
        return f"请通过工具预览虚构病例 {case_id} 的质控结果，并引用工具给出的依据。"

    tool("list_teaching_materials")
    material = tool("get_teaching_material", {"material_id": args.material_id})
    report = tool("preview_question_set", {
        "material_id": args.material_id,
        "chapter_ids": [chapter["id"] for chapter in material["chapters"]],
        "count": 4,
        "types": {"single": 1, "multiple": 1, "brief": 1, "judge": 1},
        "difficulty": {"easy": 2, "medium": 1, "hard": 1},
    })
    if not isinstance(report, dict) or len(report.get("items", [])) != 4:
        raise RuntimeError("Question preview did not return four candidate items")
    plans = tool("list_assessment_blueprints")
    tool("list_paper_revisions")
    if plans["items"]:
        readiness = tool("check_assembly_readiness", {"blueprint_id": plans["items"][0]["id"]})
        if any("items" in section for section in readiness["sections"]):
            raise RuntimeError("Blueprint readiness exposed exam items")
    print("PASS source retrieval, four question types and assembly tools")
    return f"请基于教材 {args.material_id} 生成四种题型各一题，保留教材引文。"


def start_local(stack, command, env):
    child = subprocess.Popen(
        [sys.executable, "-B", "-u", *command, "--host", "127.0.0.1", "--port", "0"],
        cwd=PROJECT, env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    )

    def stop():
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child.stdout.close()

    stack.callback(stop)
    ready = Queue(maxsize=1)

    def wait_for_address():
        for line in child.stdout:
            match = re.search(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}(?=/mcp\s|\s|$)", line)
            if match:
                ready.put(match[0])
                return
        ready.put(None)

    Thread(target=wait_for_address, daemon=True).start()
    try:
        origin = ready.get(timeout=12)
    except Empty as exc:
        raise RuntimeError(f"Local service did not report its bound port: {command[0]}") from exc
    if origin is None:
        raise RuntimeError(f"Local service exited before starting: {command[0]}")
    return origin


def app_json(origin, path, value=None):
    data = None if value is None else json.dumps(value, ensure_ascii=False).encode()
    request = urllib.request.Request(origin + path, data, {"Content-Type": "application/json"})
    with OPENER.open(request, timeout=15) as response:
        return json.load(response)


def check_rejected(url, headers, expected):
    request = urllib.request.Request(url, b"{}", {"Content-Type": "application/json", **headers})
    try:
        with OPENER.open(request, timeout=8):
            pass
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        if status == expected:
            return
        raise RuntimeError(f"MCP expected HTTP {expected}, received {status}") from exc
    raise RuntimeError(f"MCP accepted a request that should return HTTP {expected}")


def verify_frozen_run(origin, tool):
    case_id = "RX-001"
    report = app_json(origin, f"/api/cases/{case_id}/review", {})
    note = "LOCAL-SMOKE-NOTE"
    app_json(origin, f"/api/cases/{case_id}/feedback", {
        "finding_id": report["findings"][0]["id"], "decision": "appealed", "note": note,
    })
    index = tool("list_quality_runs", {"case_id": case_id, "limit": 1})
    key = report["run_key"]
    if index["runs"][0]["run_key"] != key:
        raise RuntimeError("Run index did not return the seeded run")
    snapshot = tool("get_quality_run_evidence", {"run_key": key, "case_id": case_id})
    findings = snapshot["cases"][0]["findings"]
    if len(findings) != len(report["findings"]) or note in json.dumps(snapshot):
        raise RuntimeError("Run snapshot lost findings or disclosed an audit note")
    if any("disposition" in finding for finding in findings):
        raise RuntimeError("Run snapshot disclosed human review data")
    return "/api/runs"


def verify_frozen_paper(origin, tool):
    blueprint = app_json(origin, "/api/blueprints", {
        "title": "本地联调试卷", "material_id": "demo-algorithms", "duration": 20,
        "sections": [{"title": "基础", "count": 1, "points": 5}],
    })
    preview = app_json(origin, "/api/assembly/preview", blueprint)
    paper = app_json(origin, "/api/papers", {
        "blueprint_id": blueprint["id"], "blueprint_version": blueprint["version"],
        "preview_token": preview["preview_token"], "seed": preview["seed"],
    })
    readiness = tool("check_assembly_readiness", {"blueprint_id": blueprint["id"]})
    records = tool("list_paper_revisions")
    if not readiness["ready"] or any("items" in section for section in readiness["sections"]):
        raise RuntimeError("Blueprint readiness did not preserve its data boundary")
    item = records["items"][0]
    if item["id"] != paper["id"] or any(key in item for key in ("snapshot", "answers", "items")):
        raise RuntimeError("Paper index omitted the seeded record or disclosed its contents")
    return "/api/papers"


def validate_isolated(args):
    clinical = SERVER_NAME == "record-quality-review"
    entry = "app.py" if clinical else "main.py"
    database_var = "RECORD_QUALITY_DB" if clinical else "QUESTION_STUDIO_DB"
    token = token_urlsafe(32)
    with TemporaryDirectory(prefix=f"{SERVER_NAME}-smoke-") as sandbox, ExitStack() as stack:
        env = {**os.environ, database_var: str(Path(sandbox) / "smoke.sqlite3"),
               "NEXENT_MCP_TOKEN": token, "PYTHONIOENCODING": "utf-8"}
        origin = start_local(stack, [entry], env)
        app_json(origin, "/api/health")
        bridge = str(BASE / "mcp_server.py")
        args.mcp_url = start_local(stack, [bridge, "--app-url", origin], env) + "/mcp"
        check_rejected(args.mcp_url, {}, 401)
        check_rejected(args.mcp_url, {"Authorization": f"Bearer {token}", "Origin": "https://example.invalid"}, 403)
        tool = partial(call, args.mcp_url, token=token)
        readback_path = (verify_frozen_run if clinical else verify_frozen_paper)(origin, tool)
        before = app_json(origin, readback_path)
        rechecks_before = app_json(origin, "/api/rechecks") if clinical else None
        validate_workflow(args, token)
        if (app_json(origin, readback_path) != before
                or (clinical and app_json(origin, "/api/rechecks") != rechecks_before)):
            raise RuntimeError("MCP previews changed the workspace")
        print("PASS isolated workspace, authenticated MCP, denied cross-origin access and read-only previews")


def validate_nexent(base, agent, query):
    token = os.environ.get("NEXENT_API_KEY")
    if not token:
        raise RuntimeError("Set NEXENT_API_KEY in the environment")
    request = urllib.request.Request(
        base.rstrip("/") + "/nb/v1/chat/run",
        json.dumps({
            "agent_name": agent,
            "query": query,
            "final_answer_mode": "complete",
        }, ensure_ascii=False).encode(),
        {"Authorization": "Bearer " + token, "Content-Type": "application/json",
         "Accept": "text/event-stream"},
    )
    with OPENER.open(request, timeout=120) as response:
        if response.headers.get_content_type() != "text/event-stream":
            raise RuntimeError("Nexent did not return an event stream")
        final = False
        tool_seen = False
        for line in response:
            if not line.startswith(b"data:"):
                continue
            value = line[5:].strip()
            if value == b"[DONE]":
                break
            event = json.loads(value)
            kind = event.get("type", "")
            final |= kind == "final_answer" and bool(event.get("content"))
            tool_seen |= isinstance(kind, str) and (
                kind in {"tool_call", "tool_output", "tool_result"} or kind.startswith("tool_")
            )
    if not final:
        raise RuntimeError("No complete Nexent final_answer was received")
    # The platform can hide tool events. UI history then supplies tool trace evidence.
    print("PASS Nexent SSE final answer" + (" with tool activity" if tool_seen else "; inspect the Nexent tool trace"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mcp-url", help=f"Existing MCP endpoint (default 127.0.0.1:{DEFAULT_PORT})")
    parser.add_argument("--case-id")
    parser.add_argument("--material-id", default="demo-algorithms")
    parser.add_argument("--nexent-url", help="Published Nexent origin, optionally ending in /api")
    parser.add_argument("--agent-name", help="Nexent published name, if renamed")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--candidate-only", action="store_true")
    mode.add_argument("--isolated", action="store_true", help="Start disposable local services; never use the working database")
    args = parser.parse_args()
    if args.isolated and (args.mcp_url or args.nexent_url or args.agent_name or args.case_id or args.material_id != "demo-algorithms"):
        parser.error("--isolated uses built-in fixtures and cannot target existing services")
    args.mcp_url = args.mcp_url or f"http://127.0.0.1:{DEFAULT_PORT}/mcp"
    try:
        node = check_candidate()
        print("PASS import candidate structure and prompt match")
        if args.isolated:
            validate_isolated(args)
        elif not args.candidate_only:
            query = validate_workflow(args)
            if args.nexent_url:
                validate_nexent(args.nexent_url, args.agent_name or node["name"], query)
    except (RuntimeError, ValueError, KeyError, IndexError, OSError, urllib.error.URLError) as exc:
        raise SystemExit(f"FAIL {exc}") from exc


if __name__ == "__main__":
    main()
