"""Finder launcher for the local teacher and clinical workspaces on macOS."""
from contextlib import closing
import argparse
import fcntl
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import time

from trial_workspace import trial_database, trial_environment, validate_trial_path
from workspace_snapshot import DB_DEFAULT, DB_ENV, IDENTITY, PROJECT, database_fingerprint


ROOT = Path(__file__).resolve().parents[1]
SCHOOL = PROJECT == "question-studio"
NAME = "题研工坊" if SCHOOL else "病案镜"
ENTRY = "main.py" if SCHOOL else "app.py"
DEFAULT_PORT = 8177 if SCHOOL else 8012
STATE = (ROOT / DB_DEFAULT).parent
DB = Path(os.getenv(DB_ENV, ROOT / DB_DEFAULT))


def run_output(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=4, check=False).stdout


def health(port, db):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(8192))
        if not isinstance(data, dict) or data.get("workspace_fingerprint") != database_fingerprint(db):
            return False
        if SCHOOL:
            return data.get("status") == "ok" and "model_ready" in data and "learner_origin" in data
        return data.get("ok") is True and data.get("synthetic_only") is True and "rule_version" in data
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def owner(port, db):
    """0 for an available port. Only return a pid after matching the local installation."""
    records = run_output(["/usr/sbin/lsof","-nP","-a",f"-iTCP:{port}","-sTCP:LISTEN","-Fpn"]).splitlines()
    if not records:
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
                return 0
            except OSError:
                return -1
    pids = [int(s[1:]) for s in records if s.startswith("p") and s[1:].isdecimal()]
    if len(pids) != 1 or [s for s in records if s.startswith("n")] != [f"n127.0.0.1:{port}"]:
        return -1
    pid = pids[0]
    folders = run_output(["/usr/sbin/lsof","-a","-p",str(pid),"-d","cwd","-Fn"]).splitlines()
    if "n"+str(ROOT) not in folders:
        return -1
    cmd = run_output(["/bin/ps","-p",str(pid),"-o","command="]).strip()
    python = r"(?:^|/)python(?:w|3(?:\.\d+)?)?(?:\s+-[A-Za-z]+)*\s+"
    script = r"(?:(?:\./)?|" + re.escape(str(ROOT)+"/") + ")" + re.escape(ENTRY) + r"(?:\s|$)"
    if not re.search(python + script, cmd, re.IGNORECASE) or not health(port, db):
        return -1
    return pid


def selfcheck(db, deep=True, trial=False):
    print(f"运行环境　Python {sys.version.split()[0]} ／ SQLite {sqlite3.sqlite_version}")
    if SCHOOL:
        if not trial and os.getenv("QUESTION_LEARNER_ORIGIN"):
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from learner_origin import canonical_origin
            canonical_origin(os.environ["QUESTION_LEARNER_ORIGIN"])
        has_pdf = importlib.util.find_spec("pypdf") is not None
        print("PDF 文本导入　" + ("可用" if has_pdf else "当前解释器缺少 pypdf；可先用 DOCX、TXT 或 Markdown"))
    if not (ROOT/"static/index.html").is_file() or not (ROOT/ENTRY).is_file():
        raise RuntimeError("项目文件不完整。请重新解压整个项目文件夹。")
    if not os.access(STATE if STATE.exists() else ROOT,os.W_OK):
        raise RuntimeError("项目目录无法写入。请将完整文件夹移到自己可写入的位置。")
    if not db.exists():
        print("业务数据　首次打开时建立工作库")
        return
    if not os.access(db,os.W_OK):
        raise RuntimeError("工作库无法写入，请确认当前用户有此文件的读写权限。")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as connection:
        connection.execute("PRAGMA trusted_schema=OFF")
        if not connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            print("业务数据　首次打开时初始化空工作库")
            return
        for table,required in IDENTITY.items():
            columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
            if not required <= columns:
                raise RuntimeError("现有 SQLite 文件与此项目不匹配。请核对工作库位置。")
        if deep and connection.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise RuntimeError("工作库结构校验未通过，请保留原文件并核对已有备份。")
    print("业务数据　" + ("SQLite 快速完整性检查通过" if deep else "已识别本项目工作库"))


def stop_service(port,pid,db):
    if not pid:
        print("工作台已停止。")
        return
    if owner(port, db) != pid:
        raise RuntimeError("监听进程已变化，请重新运行自检。")
    os.kill(pid, signal.SIGINT)
    for _ in range(40):
        # A service can stop answering HTTP briefly before releasing the socket.
        if owner(port, db) == 0:
            print("工作台已停止，数据保存在项目工作库。")
            return
        time.sleep(.1)
    raise RuntimeError("停止尚未确认，请稍后双击「试用自检」。")


def start_service(port, db, trial):
    diagnostic = "试用库自检" if trial else "试用自检"
    child = subprocess.Popen([sys.executable,"-B",ENTRY,"--host","127.0.0.1","--port",str(port)],
                             cwd=ROOT, env=trial_environment(db, DB_ENV) if trial else None,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(80):
            if child.poll() is not None:
                raise RuntimeError(f"服务启动失败。请双击「{diagnostic}」，检查端口、目录及数据库。")
            if owner(port, db) == child.pid:
                return
            time.sleep(.12)
        raise RuntimeError(f"服务未能就绪。请双击「{diagnostic}」查看运行环境。")
    except BaseException:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=4)
        raise


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("open","stop","check"))
    parser.add_argument("--port",type=int)
    parser.add_argument("--trial",action="store_true",help="打开独立保存的现场试用库")
    parser.add_argument("--no-browser",action="store_true",help="启动后仅显示本机地址")
    args=parser.parse_args()
    trial_port = DEFAULT_PORT + 100
    if args.port is None:
        args.port = trial_port if args.trial else DEFAULT_PORT
    if args.trial and args.port == DEFAULT_PORT:
        parser.error("正式工作台和试用工作台需要使用不同端口。")
    if not 1 <= args.port <= 65535:
        parser.error("端口应介于 1 至 65535")
    os.chdir(ROOT)
    os.umask(0o077)
    db = trial_database(ROOT / DB_DEFAULT) if args.trial else DB
    if args.trial:
        validate_trial_path(db, DB)
    label = NAME + (" · 现场试用库" if args.trial else "")
    address = f"http://127.0.0.1:{args.port}/"
    print(f"{label}　{address}",flush=True)
    if args.action == "check":
        selfcheck(db, trial=args.trial)
        pid=owner(args.port, db)
        if pid >= 0:
            start = "打开试用工作台" if args.trial else "打开工作台"
            print("服务状态　"+("本项目正在运行" if pid else f"已停止，可双击「{start}」启动"))
            return
    else:
        STATE.mkdir(exist_ok=True)
        with (STATE/f".desktop-{args.port}.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            pid=owner(args.port, db)
            if pid >= 0:
                if args.action == "stop":
                    return stop_service(args.port, pid, db)
                if not pid:
                    selfcheck(db, deep=False, trial=args.trial)
                    start_service(args.port, db, args.trial)
                if not args.no_browser:
                    result=subprocess.run(["/usr/bin/open",address],check=False)
                    if result.returncode:
                        print("浏览器未打开，请复制上方地址到浏览器。")
                stop = "停止试用工作台" if args.trial else "停止工作台"
                print(f"工作台已就绪。关闭此窗口后仍可使用；结束时双击「{stop}」。")
                return
    raise RuntimeError(f"端口 {args.port} 已占用或当前服务的程序与工作库归属无法核实。请关闭原服务后再打开本项目。")


if __name__=="__main__":
    try:
        main()
    except (OSError,sqlite3.Error,subprocess.SubprocessError,RuntimeError,ValueError) as error:
        if isinstance(error, (RuntimeError, ValueError)):
            print(str(error),file=sys.stderr)
        elif isinstance(error, sqlite3.Error):
            print("暂时无法读取工作库。请确认目录可用、已有数据库可访问，稍后再试。",file=sys.stderr)
        else:
            print("本机操作未完成。请确认项目完整解压到可写入的位置，再运行自检。",file=sys.stderr)
        sys.exit(1)
