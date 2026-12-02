"""pgmanage-server.py's maintenance options as openrds-api runs them (docs/superpowers/plans/2026-12-02-server-mode.md,
Task 2): each test runs the script in a subprocess against its own home directory and reads the metadata DB back."""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

from django.contrib.auth.hashers import check_password

PGMANAGE_DIR = Path(__file__).resolve().parents[2]
SCRIPT = PGMANAGE_DIR / "pgmanage-server.py"


class ServerCLI(TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="dm-cli-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.argvs = []

    def run_cli(self, *args, password=None):
        env = {k: v for k, v in os.environ.items() if k != "DM_PASSWORD"}
        if password is not None:
            env["DM_PASSWORD"] = password
        argv = [sys.executable, str(SCRIPT), "-d", self.home, *args]
        self.argvs.append(argv)
        return subprocess.run(argv, cwd=PGMANAGE_DIR, env=env, capture_output=True, text=True, timeout=120)

    def ok(self, *args, password=None):
        r = self.run_cli(*args, password=password)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def db(self):
        return sqlite3.connect(os.path.join(self.home, "audaxdm-server.db"))

    def user(self, name):
        with self.db() as c:
            return c.execute("select password, is_superuser from auth_user where username = ?", (name,)).fetchone()

    def usernames(self):
        with self.db() as c:
            return sorted(r[0] for r in c.execute("select username from auth_user"))

    def connection(self, alias):
        with self.db() as c:
            return c.execute("select password, server, port, database, username from app_connection where alias = ?",
                             (alias,)).fetchone()

    def test_setpassword_creates_superuser(self):
        self.ok("--setpassword", "alice", password="s3cret")
        pw, superuser = self.user("alice")
        self.assertTrue(check_password("s3cret", pw))
        self.assertTrue(superuser)

    def test_setpassword_changes_password_keeps_connections(self):
        self.ok("--setpassword", "alice", password="old")
        self.ok("-c", "alice", "postgresql", "pg1", "10.0.0.5", "5432", "postgres", "postgres", "")
        self.ok("--setpassword", "alice", password="new")
        self.assertTrue(check_password("new", self.user("alice")[0]))
        self.assertIsNotNone(self.connection("pg1"))

    def test_setpassword_requires_env(self):
        self.ok("-i")
        r = self.run_cli("--setpassword", "alice")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("DM_PASSWORD is empty", r.stderr)
        self.assertNotIn("alice", self.usernames())

    def test_createconnection_empty_password_prompts(self):
        self.ok("--setpassword", "alice", password="pw")
        self.ok("-c", "alice", "oracle", "or1", "10.0.0.7", "1521", "FREEPDB1", "SYSTEM", "")
        self.assertEqual(self.connection("or1"), ("", "10.0.0.7", "1521", "FREEPDB1", "SYSTEM"))

    def test_password_not_in_argv(self):
        self.ok("--setpassword", "alice", password="s3cret")
        self.assertFalse(any("s3cret" in a for argv in self.argvs for a in argv))

    def test_fatal_start_errors_exit_nonzero(self):
        """A run that never reaches the maintenance code must not look like success to openrds-api (or systemd)."""
        missing = os.path.join(self.home, "does-not-exist")
        r = subprocess.run([sys.executable, str(SCRIPT), "-d", missing, "--setpassword", "alice"], cwd=PGMANAGE_DIR,
                           env=dict(os.environ, DM_PASSWORD="pw"), capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Home directory does not exist", r.stdout)
