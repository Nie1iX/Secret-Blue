DOCKER ?= docker
DOCKERFILE ?= Dockerfile
DOCKER_CONTEXT ?= .
DOCKER_EXTRA_ARGS ?=

GIT_SHA := $(shell git rev-parse HEAD 2>/dev/null)
GIT_DIRTY := $(shell test -z "$$(git status --porcelain 2>/dev/null)" || echo -dirty)
TAG ?= $(GIT_SHA)
IMAGE := $(REGISTRY)/$(IMAGE_REPO)
IMAGE_TAG := $(IMAGE):$(TAG)
IMAGE_LATEST := $(IMAGE):latest

.PHONY: build push build-and-push image-info _guard-clean

_guard-clean:
	@if [ "$(FORCE)" != "1" ] && [ -n "$(GIT_DIRTY)" ]; then \
		echo "Working tree is dirty. Commit or stash changes, or use FORCE=1 with TAG=manual-..."; \
		exit 1; \
	fi

image-info:
	@echo "Image: $(IMAGE)"
	@echo "Tag: $(TAG)"
	@echo "Latest: $(IMAGE_LATEST)"
	@echo "Dirty: $(if $(GIT_DIRTY),yes,no)"

build: _guard-clean
	$(DOCKER) build $(DOCKER_EXTRA_ARGS) \
		--label "org.opencontainers.image.source=https://github.com/Nie1iX/Secret-Blue" \
		-t $(IMAGE_TAG) \
		-t $(IMAGE_LATEST) \
		-f $(DOCKERFILE) $(DOCKER_CONTEXT)

push: _guard-clean
	$(DOCKER) push $(IMAGE_TAG)
	$(DOCKER) push $(IMAGE_LATEST)

build-and-push: build push
