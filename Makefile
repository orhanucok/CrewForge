.PHONY: setup run test lint format docker-up docker-down docker-build clean

setup:
	uv sync

run:
	uv run fcc-server

test:
	uv run pytest

lint:
	uv run ruff check .

format:
	uv run ruff format .

docker-up:
	docker compose up -d

docker-down:
	docker compose down

docker-build:
	docker compose build

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".ruff_cache" -exec rm -rf {} +
	rm -rf .uv-cache .uv-python .venv
