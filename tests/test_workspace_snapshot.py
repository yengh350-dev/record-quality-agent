from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools import workspace_snapshot as snapshot


class WorkspaceSnapshots(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.source = self.directory / "active.db"
        self.archive = self.directory / "backup.zip"
        self.recovered = self.directory / "recovered.db"
        self.live = sqlite3.connect(self.source)
        self.addCleanup(self.live.close)
        self.live.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA wal_autocheckpoint=0;
            CREATE TABLE events(id INTEGER PRIMARY KEY, description TEXT);
            CREATE TABLE runs(case_id TEXT, record_digest TEXT);
            CREATE TABLE audit(case_id TEXT, finding_id TEXT);
            INSERT INTO events VALUES (1,'committed in WAL');
        """)

    def test_online_snapshot_includes_committed_wal_only(self):
        self.live.execute("INSERT INTO events VALUES (2,'not yet committed')")
        self.assertTrue(Path(f"{self.source}-wal").is_file())
        first = snapshot.make_snapshot(self.source, self.archive)
        self.live.commit()
        self.assertEqual(snapshot.recover(self.archive)["sha256"], first["sha256"])
        self.assertEqual(snapshot.recover(self.archive, self.recovered)["sha256"], first["sha256"])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.recovered.stat().st_mode) & 0o077, 0)
        with closing(sqlite3.connect(self.recovered)) as reopened:
            self.assertEqual(reopened.execute("SELECT id FROM events").fetchall(), [(1,)])
            reopened.execute("INSERT INTO events VALUES (3,'write after recovery')")
            reopened.commit()
        self.assertEqual(self.live.execute("SELECT id FROM events").fetchall(), [(1,), (2,)])

    def test_refuses_overwrite_and_orphan_wal(self):
        snapshot.make_snapshot(self.source, self.archive)
        expected = self.archive.read_bytes()
        with self.assertRaises(ValueError):
            snapshot.make_snapshot(self.source, self.archive)
        self.assertEqual(self.archive.read_bytes(), expected)
        sidecar = Path(f"{self.recovered}-wal")
        sidecar.write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            snapshot.recover(self.archive, self.recovered)
        self.assertFalse(self.recovered.exists())
        self.assertEqual(sidecar.read_bytes(), b"fixture")

    def test_modified_same_size_content_and_wrong_project_fail_before_publish(self):
        manifest = snapshot.make_snapshot(self.source, self.archive)
        with ZipFile(self.archive) as source:
            data = source.read(snapshot.DATABASE)
        broken = self.directory / "broken.zip"
        for project, raw in ((manifest["project"], data[:-1] + bytes([data[-1] ^ 1])), ("wrong-project", data)):
            with ZipFile(broken, "w") as bundle:
                bundle.writestr(snapshot.MANIFEST, json.dumps({**manifest, "project": project}))
                bundle.writestr(snapshot.DATABASE, raw)
            with self.assertRaises(ValueError):
                snapshot.recover(broken, self.recovered)
            self.assertFalse(self.recovered.exists())

    def test_concurrent_backups_publish_one_archive(self):
        def create():
            try:
                snapshot.make_snapshot(self.source, self.archive)
            except (FileExistsError, ValueError):
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(lambda _: create(), (0, 1))), 1)
        self.assertEqual(snapshot.recover(self.archive)["project"], snapshot.PROJECT)
