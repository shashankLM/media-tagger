# Every target uses the py311 conda env's Python unless ENV or PYTHON say otherwise.
ENV    ?= py311
PYTHON ?= $(shell scripts/env-python.sh $(ENV))

.PHONY: help dev bin run test lint format clean install-desktop uninstall-desktop

help:  ## List the targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

dev:  ## Install this checkout editable, with the test and lint tools
	$(PYTHON) -m pip install -e '.[dev]'

bin:  ## Write bin/media-tagger, a launcher that runs this checkout
	scripts/make-bin.sh $(ENV)

run: bin  ## Start the app from this checkout
	bin/media-tagger

install-desktop: bin  ## Add Media Tagger to your app menu, running this checkout
	bin/media-tagger --install-desktop

uninstall-desktop:  ## Remove Media Tagger from your app menu
	PYTHONPATH=src $(PYTHON) -P -m media_tagger --uninstall-desktop

test:  ## Run the test suite (offscreen, no network)
	$(PYTHON) -m pytest

lint:  ## Check lint and formatting
	$(PYTHON) -m ruff check src tests
	$(PYTHON) -m ruff format --check src tests

format:  ## Apply formatting and safe lint fixes
	$(PYTHON) -m ruff format src tests
	$(PYTHON) -m ruff check --fix src tests

clean:  ## Remove build output (keeps bin/)
	rm -rf build dist src/*.egg-info .pytest_cache .ruff_cache
