.PHONY: up down check lint types layers limits test logs logs-check

up:
	docker compose up -d --build

# Stops the stack and deletes its data.
down:
	docker compose down -v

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
	python3 scripts/download_model.py models/bge-base-en-v1.5

.corpus:
	-docker cp -q aiven-rag-app:/docs .corpus

logs:
	docker exec aiven-rag-app sh -c 'tail -n 100 /app/logs/*.log'

# Exit 1 if any critical line was logged.
logs-check:
	@docker exec aiven-rag-app sh -c '! grep -h "\"level\": \"critical\"" /app/logs/*.log'
