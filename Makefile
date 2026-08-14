REGISTRY ?= ghcr.io
IMAGE_REPO ?= nie1ix/secret-blue

include makefiles/docker.mk


# =====[ Dev ]=====
.PHONY: dev
dev:
	uv run --group dev --env-file .env watchfiles --filter python 'python -m secret_blue.app' secret_blue

.PHONY: locales
locales:
	uv run --group dev pybabel compile --directory secret_blue/locales --domain messages


# =====[ Dev Tools ]=====
.PHONY: format
format:
	uv run ruff format .

.PHONY: lint
lint:
	uv run ruff check .
	uv run ruff format .

.PHONY: fix
fix:
	uv run ruff check . --fix
	uv run ruff format .

.PHONY: test
test:
	uv run pytest --capture=no

.PHONY: deploy
deploy:
	IMAGE=$(IMAGE_LATEST) docker compose -f compose.production.yaml pull
	IMAGE=$(IMAGE_LATEST) docker compose -f compose.production.yaml up -d
