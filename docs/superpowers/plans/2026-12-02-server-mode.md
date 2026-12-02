# data-manager server mode (phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** data-manager runs on Python 3.13 as a headless server that openrds-api can provision (users and connections set from the command line, passwords never on the command line) and ships as a release tarball for the Debian 13 image builder.

**Architecture:** All changes stay in the existing server entry point `pgmanage/pgmanage-server.py` (optparse maintenance options, which exit before the web server starts) plus a new `deploy/server/` directory holding the release build script and the systemd unit. No change to the Django app or the Vue frontend.

**Tech Stack:** Python 3.13, Django 5.2, CherryPy 18.10, Vite 6 / npm, bash, systemd.

**Spec:** `~/dev/openrds-io/ui/docs/data-manager-plan.md` (Design §1, Phases item 1).

## Global Constraints

- Branch `server-mode` in data-manager; never commit to master.
- Python `~3.13` (pyproject); Debian 13's system python3.13 on the server, Homebrew `python@3.13` on the Mac.
- `psycopg2-binary==2.9.12` replaces `psycopg2==2.9.12`: no system libpq.
- Server only: nothing under `deploy/app`, `deploy/macosx`, `deploy/windows`, `deploy/linux` or the `*.spec` files changes.
- A password never appears on a command line: new options read it from the environment variable `DM_PASSWORD`.
- Release tarball name: `data-manager-<version>.tar.gz`, top directory `data-manager-<version>/`; versions are calendar tags `26.12.N` (as the ui repo uses).
- No edits to README.md or other visible .md files beyond this plan.

## Review Focus

- `DM_PASSWORD` unset or empty for `--setpassword` → exit non-zero with a message, no user changed (Task 2 test).
- `--setpassword` for a user that already has connections → connections kept (Task 2 test).
- `-c … ""` (empty DB password) → connection saved with `password == ""`, so the UI prompts (Task 2 test).
- Release tarball built from a dirty tree or without `npm run build` succeeding → script fails, no tarball (Task 3, `set -euo pipefail` + manifest check).
- Server started from the unpacked tarball on a fresh home dir → login page answers 200 (Task 3 smoke step).

---

### Task 1: Python 3.13

**Files:**
- Modify: `pyproject.toml` (`python = "~3.13"`, `psycopg2` → `psycopg2-binary = "2.9.12"`)
- Modify: `requirements.txt` (line `psycopg2==2.9.12` → `psycopg2-binary==2.9.12`)
- Modify: `poetry.lock` (regenerated)
- Modify: `pgmanage/pgmanage-server.py:9` (`import importlib.util`, already in the working tree)

**Interfaces:**
- Produces: a venv at `venv/` on python3.13 that later tasks run tests in.

- [ ] **Step 1: Rebuild the venv on 3.13 (Mac Terminal)**

```bash
cd ~/dev/openrds-io/data-manager
git checkout -b server-mode            # carries the importlib fix
brew install python@3.13
rm -rf venv && "$(brew --prefix python@3.13)/bin/python3.13" -m venv venv
source venv/bin/activate && pip install --upgrade pip
```

- [ ] **Step 2: Edit `requirements.txt` and `pyproject.toml` as listed above, then install**

Run: `pip install -r requirements.txt`
Expected: every package installs from a wheel (no "Building wheel for" lines for pymssql, oracledb, psycopg2-binary).

- [ ] **Step 3: Regenerate the lock**

Run: `pipx run poetry lock` (or `poetry lock` if installed)
Expected: `poetry.lock` rewritten, `python-versions = "~3.13"` in its metadata.

- [ ] **Step 4: Run the local backend tests**

Run: `python pgmanage/manage.py test app.tests.test_views app.tests.test_models app.tests.test_bgjob app.tests.test_commands_history app.tests.test_erd app.tests.test_file_manager app.tests.test_process_executor app.tests.test_tree_snippets app.tests.test_tree_sqlite`
Expected: `OK` (these need no Docker databases). Any failure is a 3.13 incompatibility: fix it in this task.

- [ ] **Step 5: Server still starts**

Run: `cd pgmanage && python pgmanage-server.py -d "$(mktemp -d)" -p 8011` then in another tab `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8011/`
Expected: `200` (or `302` to the sign-in page); Ctrl-C the server.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml poetry.lock requirements.txt pgmanage/pgmanage-server.py docs/superpowers/plans
git commit -m "Python 3.13; psycopg2-binary; importlib.util import for server mode"
```

### Task 2: Provisioning options for openrds-api

**Files:**
- Modify: `pgmanage/pgmanage-server.py` (Management Options group and the maintenance section before `if maintenance_action == True:`)
- Test: `pgmanage/app/tests/test_server_cli.py`

**Interfaces:**
- Produces (what openrds-api's provider will exec, phase 2):
  - `pgmanage-server.py -d HOME --setpassword USERNAME` with env `DM_PASSWORD`: creates USERNAME as a superuser if missing, else sets its password; exit 0. Unset/empty `DM_PASSWORD`: prints `DM_PASSWORD is empty` to stderr, exit 2, nothing changed.
  - Existing, unchanged: `-i` (init home), `-x USER` (drop), `-m USER -j` (list connections as JSON: keys `id, technology, alias, host, port, database, user, …`), `-c USER TECH TITLE HOST PORT DB DBUSER DBPASSWORD` (`""` for no password).

- [ ] **Step 1: Write the failing tests in `test_server_cli.py`**

Each test runs the script in a subprocess (`sys.executable`, `cwd=pgmanage/`) with `-d` set to a `tempfile.mkdtemp()` per test.

```python
def test_setpassword_creates_superuser():      # env DM_PASSWORD=s3cret, --setpassword alice
    # then -l -j lists alice; Django check_password("s3cret") on that sqlite DB is True; is_superuser True
def test_setpassword_changes_password_keeps_connections():
    # create alice, -c alice postgresql pg1 10.0.0.5 5432 postgres postgres "", --setpassword alice with DM_PASSWORD=new
    # -m alice -j still lists pg1; check_password("new") is True
def test_setpassword_requires_env():           # no DM_PASSWORD
    # returncode == 2, "DM_PASSWORD is empty" in stderr, -l -j lists only admin
def test_createconnection_empty_password_prompts():
    # -c alice oracle or1 10.0.0.7 1521 FREEPDB1 SYSTEM ""  -> Connection.password == "" for alias or1
def test_password_not_in_argv():
    # --setpassword alice with DM_PASSWORD=s3cret: "s3cret" never in the args list passed to subprocess (guards the API contract)
```

Read users/connections back by opening `<home>/audaxdm.db` (path: `pgmanage.settings.SQLITE_PATH` naming, `APP_DB_NAME = 'audaxdm'`) with `sqlite3` and checking hashes via `django.contrib.auth.hashers.check_password`.

- [ ] **Step 2: Run to see them fail**

Run: `python pgmanage/manage.py test app.tests.test_server_cli -v 2`
Expected: the three `setpassword` tests FAIL with `no such option: --setpassword`; the empty-password test passes already.

- [ ] **Step 3: Add `--setpassword USERNAME`**

In the Management Options group: `group.add_option("-w", "--setpassword", dest="setpassword", nargs=1, metavar="username", help="create or update a super user; the password comes from the DM_PASSWORD environment variable")`. In the maintenance section: read `os.environ.get("DM_PASSWORD")`; empty → `print(..., file=sys.stderr)`, `sys.exit(2)`; user exists → `set_password` + `save`; else `create_user(name, pwd, True)`. Set `maintenance_action = True`.

- [ ] **Step 4: Run the tests**

Run: `python pgmanage/manage.py test app.tests.test_server_cli -v 2`
Expected: 5 tests, `OK`.

- [ ] **Step 5: Commit**

```bash
git add pgmanage/pgmanage-server.py pgmanage/app/tests/test_server_cli.py
git commit -m "server: --setpassword (password from DM_PASSWORD) for openrds-api provisioning"
```

### Task 3: Release tarball and systemd unit

**Files:**
- Create: `deploy/server/build-release.sh`
- Create: `deploy/server/data-manager.service`

**Interfaces:**
- Consumes: Task 1's requirements.txt.
- Produces (phase 2's `agent-datamanager.sh build-image` relies on this layout):
  - `deploy/server/release/data-manager-<version>.tar.gz` containing `data-manager-<version>/{requirements.txt, data-manager.service, pgmanage/…}` with `pgmanage/app/static/dist/.vite/manifest.json` present and no `pgmanage_frontend/`, `node_modules`, `*.map`, `*.scss`, `deploy.old`, `*.spec`, `app/tests*`.
  - Unpacked at `/opt/data-manager/`; venv at `/opt/data-manager/venv`; home dir `/var/lib/data-manager`.

- [ ] **Step 1: Write `build-release.sh VERSION`**

`set -euo pipefail`; refuse to run if `git status --porcelain` is non-empty; `git archive HEAD` into a temp dir (so only committed files ship); in the copy: `npm ci && npm run build` in `pgmanage/app/static/pgmanage_frontend`; fail if `pgmanage/app/static/dist/.vite/manifest.json` is missing; set `PGMANAGE_VERSION = 'Audax Data Manager VERSION (OpenRDS)'` and `PGMANAGE_SHORT_VERSION = 'VERSION'` in the copy's `pgmanage/pgmanage/custom_settings.py` (and `DEV_MODE = False`); remove the excluded paths listed above; copy `deploy/server/data-manager.service` to the top; `tar czf` into `deploy/server/release/`. Add `deploy/server/release/` to `.gitignore`.

- [ ] **Step 2: Write `data-manager.service`**

`[Service]` `User=datamanager`, `Group=datamanager`, `WorkingDirectory=/opt/data-manager/pgmanage`, `ExecStart=/opt/data-manager/venv/bin/python /opt/data-manager/pgmanage/pgmanage-server.py -d /var/lib/data-manager`, `Restart=on-failure`, `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/data-manager`; `[Install] WantedBy=multi-user.target`.

- [ ] **Step 3: Build it**

Run: `git add -A deploy/server .gitignore && git commit -m "deploy/server: release tarball and systemd unit" && deploy/server/build-release.sh 26.12.1`
Expected: `deploy/server/release/data-manager-26.12.1.tar.gz`; `tar tzf … | grep -c manifest.json` → `1`; `tar tzf … | grep -cE 'node_modules|pgmanage_frontend|\.map$|\.scss$'` → `0`.

- [ ] **Step 4: Smoke test the tarball**

```bash
T=$(mktemp -d) && tar xzf deploy/server/release/data-manager-26.12.1.tar.gz -C "$T"
cd "$T"/data-manager-26.12.1 && python3.13 -m venv venv && venv/bin/pip install -q -r requirements.txt
H=$(mktemp -d); venv/bin/python pgmanage/pgmanage-server.py -d "$H" -i
DM_PASSWORD=pw venv/bin/python pgmanage/pgmanage-server.py -d "$H" --setpassword alice
venv/bin/python pgmanage/pgmanage-server.py -d "$H" -p 8012 &   # then:
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8012/ ; kill %1
```
Expected: `200` or `302`; signing in as alice / pw in a browser shows the version `26.12.1`.

- [ ] **Step 5: Commit any fixes from the smoke test**

```bash
git add deploy/server && git commit -m "deploy/server: fixes from tarball smoke test"
```

### Task 4: Publish the release

**Files:** none (GitHub).

**Interfaces:**
- Produces: `https://github.com/openrds-io/data-manager/releases/download/26.12.1/data-manager-26.12.1.tar.gz`, the value of openrds-api's `datamanager_release_url` in phase 2.

- [ ] **Step 1: Merge and tag (after review)**

```bash
git checkout master && git merge --no-ff server-mode && git tag 26.12.1 && git push origin master 26.12.1
```

- [ ] **Step 2: Create the release with the tarball**

Run: `gh release create 26.12.1 deploy/server/release/data-manager-26.12.1.tar.gz -R openrds-io/data-manager -t 26.12.1 -n "Server-mode release for OpenRDS"`
Expected: the download URL above answers 200 with `curl -sIL … | head -1` (public repo) — if the repo is private, the phase 2 plan adds a token.
