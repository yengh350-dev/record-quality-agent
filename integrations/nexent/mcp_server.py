"""Stateless JSON MCP transport for the project's local business API."""

import argparse
import hmac
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from tools import DEFAULT_APP, DEFAULT_PORT, SERVER_NAME, TOOLS, dispatch

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
VERSION = "1.5.0"
MAX_REQUEST = 65_536
MAX_RESPONSE = 2_000_000
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


class ToolError(Exception):
    """The configured local business service could not fulfill the call."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def upstream(base: str, path: str, query=None, payload=None):
    url = base + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={
        "Accept": "application/json",
        "Content-Type": "application/json",
    })
    try:
        with OPENER.open(req, timeout=45) as response:
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ToolError("应用返回过长。请缩小请求范围。")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read(4_096))
            if isinstance(body, dict):
                explanation = body.get("error") or body.get("detail") or body.get("message")
                if isinstance(explanation, str) and exc.code < 500:
                    detail = "：" + explanation[:300]
        except (ValueError, OSError):
            pass
        raise ToolError(f"应用返回 HTTP {exc.code}{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ToolError("应用暂不可用。请确认本地业务服务已启动，再重试。") from exc


def validate(value: Any, schema: dict, label="arguments"):
    """Validate the limited JSON Schema vocabulary used by these tool contracts."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{label} 应为对象")
        fields = schema.get("properties", {})
        missing = set(schema.get("required", [])) - value.keys()
        if missing:
            raise ValueError(f"{label} 缺少 {', '.join(sorted(missing))}")
        unknown = value.keys() - fields.keys()
        extra = schema.get("additionalProperties", False)
        if unknown and not extra:
            raise ValueError(f"{label} 含未定义字段")
        if len(value) > schema.get("maxProperties", 100):
            raise ValueError(f"{label} 字段过多")
        for key, item in value.items():
            if len(key) > 128:
                raise ValueError(f"{label} 字段名过长")
            rule = fields.get(key, extra)
            if isinstance(rule, dict):
                validate(item, rule, f"{label}.{key}")
    elif kind == "string":
        if not isinstance(value, str) or not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 500):
            raise ValueError(f"{label} 字符串长度无效")
        if schema.get("pattern") and not re.fullmatch(schema["pattern"], value):
            raise ValueError(f"{label} 格式无效")
    elif kind == "integer":
        if type(value) is not int or not schema.get("minimum", 0) <= value <= schema.get("maximum", 2_147_483_647):
            raise ValueError(f"{label} 超出整数范围")
    elif kind == "array":
        if not isinstance(value, list) or not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 50):
            raise ValueError(f"{label} 列表长度无效")
        for item in value:
            validate(item, schema["items"], label)
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{label} 选项无效")


def answer(request_id, result=None, error=None):
    value = {"jsonrpc": "2.0", "id": request_id}
    value["error" if error else "result"] = error if error else result
    return value


def error(request_id, code, message):
    return answer(request_id, error={"code": code, "message": message})


def process(data, base):
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0" or not isinstance(data.get("method"), str):
        return error(None, -32600, "Invalid Request")
    method = data["method"]
    request_id = data.get("id")
    if "id" not in data:
        return None
    if type(request_id) not in (str, int):
        return error(None, -32600, "Invalid request ID")
    params = data.get("params", {})
    if not isinstance(params, dict):
        return error(request_id, -32602, "Invalid params")
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {
            "protocolVersion": requested if requested in PROTOCOLS else "2025-06-18",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": VERSION},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": list(TOOLS.values())}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            return error(request_id, -32602, "Unknown tool")
        arguments = params.get("arguments", {})
        try:
            validate(arguments, TOOLS[name]["inputSchema"])
            value = dispatch(name, arguments, lambda *args, **kwargs: upstream(base, *args, **kwargs))
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
            if isinstance(value, dict):
                result["structuredContent"] = value
        except (ToolError, ValueError) as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        except (KeyError, TypeError):
            result = {"isError": True, "content": [{"type": "text", "text": "业务服务的返回格式与工具契约不一致。"}]}
    else:
        return error(request_id, -32601, "Method not found")
    return answer(request_id, result)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Tool requests may contain business material. Keep access logs silent.
        return

    def reply(self, status, payload=None, extra=None):
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else b""
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def admitted(self):
        if urllib.parse.urlsplit(self.path).path != "/mcp":
            self.reply(404)
            return False
        host = self.headers.get("Host", "")
        try:
            hostname = urllib.parse.urlsplit("//" + host).hostname
        except ValueError:
            hostname = None
        origin = self.headers.get("Origin")
        if hostname not in self.server.allowed_hosts or (
            origin and origin not in (f"http://{host}", f"https://{host}")
        ):
            self.reply(403)
            return False
        token = self.server.token
        if token and not hmac.compare_digest(
            self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
        ):
            self.reply(401, extra={"WWW-Authenticate": "Bearer"})
            return False
        return True

    def do_GET(self):
        if self.admitted():
            self.reply(405, extra={"Allow": "POST"})

    do_DELETE = do_GET

    def do_POST(self):
        if not self.admitted():
            return
        protocol = self.headers.get("MCP-Protocol-Version")
        if protocol and protocol not in PROTOCOLS:
            self.reply(400, error(None, -32600, "Unsupported MCP protocol version"))
            return
        accept = self.headers.get("Accept", "")
        if accept and "application/json" not in accept and "*/*" not in accept:
            self.reply(406)
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_REQUEST:
            self.reply(413 if length > MAX_REQUEST else 400)
            return
        try:
            self.connection.settimeout(10)
            data = json.loads(self.rfile.read(length))
            self.connection.settimeout(55)
        except (ValueError, OSError):
            self.reply(400, error(None, -32700, "Parse error"))
            return
        response = process(data, self.server.app_url)
        self.reply(202 if response is None else 200, response)


def main():
    parser = argparse.ArgumentParser(description=f"Run the {SERVER_NAME} MCP bridge")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--app-url", default=DEFAULT_APP)
    parser.add_argument("--allowed-host", action="append", default=[])
    args = parser.parse_args()
    token = os.environ.get("NEXENT_MCP_TOKEN", "")
    if args.host not in {"localhost", "127.0.0.1"} and len(token) < 24:
        parser.error("Non-loopback binding requires NEXENT_MCP_TOKEN of at least 24 characters")
    app = urllib.parse.urlsplit(args.app_url)
    if app.scheme not in ("http", "https") or not app.hostname or app.username or app.password or app.query or app.fragment or app.path not in ("", "/"):
        parser.error("--app-url must be a trusted HTTP(S) origin with no path or credentials")
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.token = token
        server.app_url = args.app_url.rstrip("/")
        server.allowed_hosts = LOCAL_HOSTS | set(args.allowed_host) | {args.host}
        print(f"{SERVER_NAME} MCP · http://{args.host}:{server.server_port}/mcp", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
