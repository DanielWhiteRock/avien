#!/bin/sh
# Fetch one commit of the docs repository into /docs. Needs the network only the first time.
set -eu
cd /docs
git config --global --add safe.directory /docs
if [ "$(git rev-parse HEAD 2>/dev/null || true)" = "$DOCS_COMMIT" ]; then
  echo "docs already at $DOCS_COMMIT"
  exit 0
fi
[ -d .git ] || git init -q
for try in 1 2 3; do
  if git fetch -q --depth 1 "$DOCS_REPO" "$DOCS_COMMIT"; then
    git -c advice.detachedHead=false checkout -q --force "$DOCS_COMMIT"
    echo "docs fetched at $DOCS_COMMIT"
    exit 0
  fi
  echo "fetch failed (try $try of 3)" >&2
  sleep 3
done
echo "Could not fetch $DOCS_REPO. Check the network, then run docker compose up -d again." >&2
exit 1
