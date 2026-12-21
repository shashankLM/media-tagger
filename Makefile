# Every target uses the py311 conda env's Python (python3 when there is no such env),
# unless ENV names another env or PYTHON names a Python.
ENV    ?=
PYTHON ?= $(shell scripts/env-python.sh $(ENV))

.PHONY: help dev bin run install test lint format clean install-desktop uninstall-desktop deb \
	release

help:  ## List the targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

dev:  ## Install this checkout editable, with the test and lint tools
	$(PYTHON) -m pip install -e '.[dev]'

bin:  ## Write bin/media-tagger, a launcher that runs this checkout
	scripts/make-bin.sh $(ENV)

run: bin  ## Start the app from this checkout
	bin/media-tagger

install:  ## Make this checkout your user install (REV=HEAD: its commit; VERSION=0.2.0: a release)
	MEDIA_TAGGER_VERSION=$(VERSION) sh scripts/install.sh $(if $(VERSION),,--local$(if $(REV),=$(REV)))

install-desktop: bin  ## Add Media Tagger to your app menu, running this checkout
	scripts/install-desktop.sh

uninstall-desktop:  ## Remove Media Tagger from your app menu
	scripts/install-desktop.sh --remove

deb:  ## Build dist/media-tagger_<version>_<arch>.deb (fresh venv, tests, PyInstaller)
	packaging/build-deb.sh $(PYTHON)

release:  ## Release VERSION=0.2.0 from main: tag, push, publish on GitHub (NOTES=file: its notes)
	sh scripts/release.sh $(VERSION) $(if $(NOTES),--notes $(NOTES))

test:  ## Run the test suite (offscreen, no network)
	$(PYTHON) -m pytest

lint:  ## Check lint and formatting
	$(PYTHON) -m ruff check src tests packaging main.py
	$(PYTHON) -m ruff format --check src tests packaging main.py

format:  ## Apply formatting and safe lint fixes
	$(PYTHON) -m ruff format src tests packaging main.py
	$(PYTHON) -m ruff check --fix src tests packaging main.py

clean:  ## Remove build output (keeps bin/)
	rm -rf build dist src/*.egg-info .pytest_cache .ruff_cache
