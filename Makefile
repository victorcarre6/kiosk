PYTHON ?= python3
PLAYWRIGHT_PYTHON ?= $(PYTHON)
export TZ := UTC
export PYTHONHASHSEED := 0
export PYTHONDONTWRITEBYTECODE := 1
export PYTHONPATH := data/tnr:tests

.PHONY: test smoke tnr tnr-freeze latency-baseline screenshots screenshots-host

test:
	timeout 13s $(PYTHON) -m unittest discover -s tests/tdd

smoke:
	$(PYTHON) -m unittest discover -s tests/tdd -p test_kiosk_smoke.py

tnr-freeze:
	$(PYTHON) data/tnr/prepare.py freeze

tnr:
	$(PYTHON) -m unittest discover -s tests/tnr

latency-baseline:
	$(PYTHON) tests/latency.py

screenshots:
	$(PYTHON) scripts/capture.py
	$(PLAYWRIGHT_PYTHON) scripts/rasterize.py

screenshots-host:
	. ./kiosk-env.sh && $(PYTHON) scripts/capture.py --host
	$(PLAYWRIGHT_PYTHON) scripts/rasterize.py
