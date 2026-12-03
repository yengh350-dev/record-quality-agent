"""Create, verify, and recover a portable copy of the local SQLite workspace."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PROJECT, DB_ENV, DB_DEFAULT = "record-quality", "RECORD_QUALITY_DB", ".local/reviews.sqlite3"
IDENTITY = {"runs": {"case_id", "record_digest"}, "audit": {"case_id", "finding_id"}}
DATABASE = "workspace.sqlite3"
MANIFEST = "manifest.json"
CHUNK = 1024 * 1024


def database_fingerprint(path):
    """Identify the physical workspace without returning its path or reading business rows."""
    canonical = Path(path).resolve(strict=True)
    info = canonical.stat()
    identity = b"\x00".join((PROJECT.encode("ascii"), os.fsencode(canonical),
                             str(info.st_dev).encode("ascii"), str(info.st_ino).encode("ascii")))
    return hashlib.sha256(identity).hexdigest()


def seal(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for part in iter(lambda: source.read(CHUNK), b""):
            digest.update(part)
    return digest.hexdigest()


def connect_readonly(path, immutable=False):
    options = "?mode=ro&immutable=1" if immutable else "?mode=ro"
    return sqlite3.connect(path.resolve().as_uri() + options, uri=True, timeout=4)


def check_database(path):
    with closing(connect_readonly(path, immutable=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        for table, expected in IDENTITY.items():
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if not expected <= columns:
                raise ValueError("SQLite 文件与本项目的工作库结构不匹配。")
        if conn.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise ValueError("SQLite 完整性检查失败。")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("工作库存在外键不一致。")


def new_target(path, sqlite_output=False):
    if not path.parent.is_dir():
        raise ValueError("请先创建目标文件所在目录。")
    candidates = [path]
    if sqlite_output:
        candidates.extend(Path(f"{path}{suffix}") for suffix in ("-wal", "-shm", "-journal"))
    if any(os.path.lexists(item) for item in candidates):
        raise ValueError("目标文件或其 SQLite 附件已存在，请选择新路径。")


def publish(staged, path, sqlite_output=False):
    new_target(path, sqlite_output)
    with staged.open("rb") as source:
        os.fsync(source.fileno())
    # Exclusive publication prevents either concurrent invocation from overwriting the first result.
    os.link(staged, path)


def copy_online(source, target):
    deadline = monotonic() + 45

    def progress(status, remaining, total):
        if status != sqlite3.SQLITE_DONE and monotonic() >= deadline:
            raise TimeoutError("工作库写入繁忙，未能及时取得一致快照。")

    target.touch(mode=0o600, exist_ok=False)
    with closing(connect_readonly(source)) as incoming, closing(sqlite3.connect(target)) as outgoing:
        incoming.backup(outgoing, pages=256, progress=progress, sleep=0.04)
        if outgoing.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise ValueError("无法生成独立的 SQLite 副本。")


def make_snapshot(source, archive):
    new_target(archive)
    with TemporaryDirectory(prefix=".workspace-save-", dir=archive.parent) as directory:
        folder = Path(directory)
        staged_db, staged_zip = folder / DATABASE, folder / "snapshot.zip"
        copy_online(source, staged_db)
        check_database(staged_db)
        manifest = {"format": 1, "project": PROJECT, "bytes": staged_db.stat().st_size,
                    "sha256": seal(staged_db), "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        staged_zip.touch(mode=0o600, exist_ok=False)
        with ZipFile(staged_zip, "w", compression=ZIP_DEFLATED, compresslevel=5) as output:
            output.writestr(MANIFEST, json.dumps(manifest, sort_keys=True))
            output.write(staged_db, DATABASE)
        # Confirm the packaged bytes independently of the source connection.
        with ZipFile(staged_zip) as result:
            if result.testzip() is not None:
                raise ValueError("备份封装校验失败。")
        publish(staged_zip, archive)
        return manifest


def extract_checked(archive, target):
    with ZipFile(archive) as bundle:
        if sorted(bundle.namelist()) != sorted((MANIFEST, DATABASE)) or bundle.getinfo(MANIFEST).file_size > 2048:
            raise ValueError("备份包的文件清单不受支持。")
        manifest = json.loads(bundle.read(MANIFEST))
        if (not isinstance(manifest, dict) or type(manifest.get("format")) is not int or manifest["format"] != 1
                or manifest.get("project") != PROJECT):
            raise ValueError("备份格式或所属项目不匹配。")
        size, digest = manifest.get("bytes"), manifest.get("sha256")
        if (type(size) is not int or size < 512 or size != bundle.getinfo(DATABASE).file_size
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("备份清单的数据大小或摘要无效。")
        if shutil.disk_usage(target.parent).free < size:
            raise ValueError("没有足够磁盘空间完成备份校验。")
        calculated, copied = hashlib.sha256(), 0
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as output, bundle.open(DATABASE) as source:
            for part in iter(lambda: source.read(CHUNK), b""):
                copied += len(part)
                calculated.update(part)
                output.write(part)
        if size != copied or digest != calculated.hexdigest():
            raise ValueError("备份内容与清单摘要不一致。")
    check_database(target)
    return manifest


def recover(archive, output=None):
    if output is not None:
        new_target(output, sqlite_output=True)
    with TemporaryDirectory(prefix=".workspace-check-", dir=None if output is None else output.parent) as directory:
        staged = Path(directory) / DATABASE
        manifest = extract_checked(archive, staged)
        if output is not None:
            publish(staged, output, sqlite_output=True)
        return {key: manifest[key] for key in ("project", "bytes", "sha256")}


def main():
    cli = argparse.ArgumentParser(description="本机工作库备份与恢复验证")
    commands = cli.add_subparsers(dest="command", required=True)
    create = commands.add_parser("backup", help="给运行中的工作库创建一致快照")
    create.add_argument("archive", type=Path)
    create.add_argument("--db", type=Path, default=Path(os.getenv(DB_ENV, ROOT / DB_DEFAULT)))
    verify = commands.add_parser("verify", help="核对快照摘要、结构和完整性")
    verify.add_argument("archive", type=Path)
    restore = commands.add_parser("restore", help="校验并恢复到新工作库文件")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        manifest = (make_snapshot(args.db.expanduser(), args.archive.expanduser()) if args.command == "backup"
                    else recover(args.archive.expanduser(), args.output.expanduser() if args.command == "restore" else None))
    except (OSError, ValueError, sqlite3.Error, BadZipFile, RuntimeError) as error:
        print(f"工作库操作未完成。{error}", file=sys.stderr)
        return 1
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
