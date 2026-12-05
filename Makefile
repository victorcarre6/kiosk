PYTHON ?= python3
export TZ := UTC
export PYTHONHASHSEED := 0
export PYTHONDONTWRITEBYTECODE := 1
export PYTHONPATH := data/tnr:tests

.PHONY: test smoke

test:
	timeout 13s $(PYTHON) -m unittest discover -s tests/tdd

smoke:
	$(PYTHON) -m unittest discover -s tests/tdd -p test_kiosk_smoke.py
