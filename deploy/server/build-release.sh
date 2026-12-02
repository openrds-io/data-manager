#!/bin/bash
# data-manager-<version>.tar.gz for openrds-api's Debian 13 image builder (server mode only): the committed tree, the
# Vue bundle built, the frontend sources and desktop/test files left out. Python packages are installed on the target:
#   pip install -r requirements.txt && pip install --no-deps -r requirements-nodeps.txt
set -euo pipefail
VERSION="${1:?usage: $0 VERSION   (a calendar version, e.g. 26.12.1)}"
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$ROOT"
if [ -n "$(git status --porcelain)" ]; then
    echo "the working tree has uncommitted changes: only committed files ship, so commit first" >&2
    exit 1
fi

NAME="data-manager-$VERSION"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
DEST="$WORK/$NAME"
mkdir -p "$DEST"
git archive HEAD | tar -x -C "$DEST"

echo "building the Vue bundle"
(cd "$DEST/pgmanage/app/static/pgmanage_frontend" && npm ci --no-audit --no-fund && npm run build)
if [ ! -f "$DEST/pgmanage/app/static/dist/.vite/manifest.json" ]; then
    echo "the Vite build left no dist/.vite/manifest.json" >&2
    exit 1
fi

CS="$DEST/pgmanage/pgmanage/custom_settings.py"
sed -i.orig \
    -e "s/^PGMANAGE_VERSION = .*/PGMANAGE_VERSION = 'Audax Data Manager $VERSION (OpenRDS)'/" \
    -e "s/^PGMANAGE_SHORT_VERSION = .*/PGMANAGE_SHORT_VERSION = '$VERSION'/" \
    -e "s/^DEV_MODE = True/DEV_MODE = False/" "$CS"
rm -f "$CS.orig"
grep -q "^PGMANAGE_SHORT_VERSION = '$VERSION'$" "$CS"

cp deploy/server/data-manager.service "$DEST/"
rm -rf "$DEST/pgmanage/app/static/pgmanage_frontend" "$DEST/pgmanage/deploy.old" "$DEST"/pgmanage/*.spec \
       "$DEST/pgmanage/app/tests" "$DEST/pgmanage/app/tests.old" "$DEST/deploy" "$DEST/artwork" "$DEST/docs" "$DEST/tests"
find "$DEST" \( -name '*.map' -o -name '*.scss' \) -delete

mkdir -p deploy/server/release
tar -czf "deploy/server/release/$NAME.tar.gz" -C "$WORK" "$NAME"
echo "deploy/server/release/$NAME.tar.gz"
