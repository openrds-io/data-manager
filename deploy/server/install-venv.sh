#!/bin/sh
# Ships at the top of the release tarball: the one install command. pgspecial goes in without its dependencies (it
# requires the psycopg2 source distribution; psycopg2-binary, in requirements.txt, provides the same module).
#   ./install-venv.sh            (PYTHON=/path/to/python3.13 to choose the interpreter)
set -eu
cd "$(dirname "$0")"
"${PYTHON:-python3}" -m venv venv
venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
venv/bin/pip install -q --disable-pip-version-check --no-deps -r requirements-nodeps.txt
