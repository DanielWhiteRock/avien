#!/bin/sh
# Use the server from Claude Code the way a reviewer would: three questions, no hints.
# Needs the running stack and a logged-in `claude`. Uses a little of your Claude plan.
set -eu
cd "$(dirname "$0")/.."
MODEL="${MODEL:-claude-sonnet-5-5}"
WORK="$(mktemp -d)"
# Headless Claude has nobody to ask, so copying a file into the inbox is allowed beforehand.
trap 'rm -rf "$WORK"; rm -f inbox/smoke-*.md' EXIT
failed=0

ask() { # name, text the answer must contain, tool that must be used, prompt
  name="$1"; expected="$2"; tool="$3"; prompt="$4"
  claude -p "$prompt" --model "$MODEL" --mcp-config .mcp.json --strict-mcp-config \
    --setting-sources "" --no-session-persistence --output-format stream-json --verbose \
    --add-dir "$WORK" --allowedTools "mcp__aiven-rag" "Bash(cp:*)" > "$WORK/$name.jsonl" < /dev/null || true
  python3 - "$WORK/$name.jsonl" "$name" "$expected" "$tool" <<'PY' || failed=1
import json, sys

path, name, expected, tool = sys.argv[1:]
events = [json.loads(line) for line in open(path) if line.startswith("{")]
used = [
    block["name"]
    for event in events if event["type"] == "assistant"
    for block in event["message"]["content"] if block["type"] == "tool_use"
]
answer = next((e.get("result", "") for e in events if e["type"] == "result"), "")
good = expected.lower() in answer.lower() and any(tool in one for one in used)
print(f"{'ok  ' if good else 'FAIL'} {name}: tools {used}\n     {' '.join(answer.split())[:600]}\n")
sys.exit(not good)
PY
}

printf '# Office\n\nThe spare key is with the gardener, Petra.\n' > inbox/smoke-office.md
printf '# Release plan\n\nVersion 9 ships on the second Tuesday of March.\n' > "$WORK/smoke-release-plan.md"

ask docs "75" search \
  "How many connections can I open per GB of RAM on an Aiven for MySQL plan with 2 GB?"
ask inbox "Petra" ingest \
  "Ingest the file smoke-office.md and tell me who has the spare key."
ask outside "Tuesday" ingest \
  "Add $WORK/smoke-release-plan.md to the knowledge base, then tell me when version 9 ships."
for uri in inbox/smoke-office.md inbox/smoke-release-plan.md text:smoke-release-plan.md; do
  docker exec aiven-rag-app rag delete "$uri" > /dev/null 2>&1 || true
done
exit $failed
