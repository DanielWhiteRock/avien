.PHONY: up down verify-ingest seed-embeddings check lint types layers limits test logs logs-check audit eval eval-answers eval-summary

up:
	docker compose up -d --build

# Stops the stack and deletes its data.
down:
	docker compose down -v

# Every docs file is in the index and no text was lost; exit 1 otherwise.
verify-ingest:
	docker exec aiven-rag-app rag verify

# Compute every embedding with the model in the container (about 15 minutes) and write the
# seed file. Needed after a change to the chunker or the model. Deletes the index first.
seed-embeddings:
	docker exec aiven-rag-app rag reindex --no-seed --yes
	docker exec aiven-rag-app rag export-seed /tmp/seed \
		--docs-commit $$(docker exec aiven-rag-app cat /docs/.git/HEAD)
	docker cp aiven-rag-app:/tmp/seed/. seeds/embeddings

# Score the search with the golden questions; exit 1 below evals/thresholds.json.
# make eval SET=heldout LABEL=first_pass
SET ?= golden
LABEL ?=
COMMIT = $(shell git rev-parse --short HEAD)$(shell git diff --quiet HEAD -- src seeds || echo -dirty)
eval:
	docker exec aiven-rag-app rm -rf /tmp/out
	docker cp -q evals/. aiven-rag-app:/tmp/evals
	docker exec aiven-rag-app rag eval /tmp/evals/$(SET).jsonl --out /tmp/out \
		--commit "$(COMMIT)" --label "$(LABEL)" --thresholds /tmp/evals/thresholds.json; \
		code=$$?; docker cp -q aiven-rag-app:/tmp/out/. eval_reports && exit $$code

# Let Claude answer the questions through the MCP server, and a judge score the answers.
# Runs on this machine with your Claude login, and uses your plan.
eval-answers:
	uv run rag eval-answers $(firstword $(wildcard evals/$(SET).jsonl evals/groups/$(SET).jsonl)) --commit "$(COMMIT)" --label "$(LABEL)" --resume

# All reports on one page: eval_reports/SUMMARY.md
eval-summary:
	uv run rag eval-summary eval_reports

# Known vulnerabilities in the locked dependencies. Needs the network.
audit:
	uv export --frozen --no-dev --no-emit-project -q -o /tmp/aiven-rag-requirements.txt
	uvx pip-audit --disable-pip -r /tmp/aiven-rag-requirements.txt

check: lint types layers limits test

lint:
	uv run ruff check .
	uv run ruff format --check .

types:
	uv run mypy

layers:
	uv run lint-imports

limits:
	uv run python scripts/check_limits.py --max-lines 400 --min-test-ratio 0.70 --report-ratio-only

# Some tests use the real docs and the real model; without a copy they are skipped.
test: .corpus models
	uv run pytest

models:
	python3 scripts/download_model.py models/bge-small-en-v1.5

.corpus:
	-docker cp -q aiven-rag-app:/docs .corpus

logs:
	docker exec aiven-rag-app sh -c 'tail -n 100 /app/logs/*.log'

# Exit 1 if any critical line was logged.
logs-check:
	@docker exec aiven-rag-app sh -c '! grep -h "\"level\": \"critical\"" /app/logs/*.log'
