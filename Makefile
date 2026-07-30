BASEX ?= basex
PYTHON ?= python3
PORT ?= 3000

.PHONY: check model-test python-test run

check: model-test python-test

model-test:
	$(BASEX) -bselfTest=true model/name_collision.xq

python-test:
	PYTHONPATH=. BASEX_BIN=$(BASEX) $(PYTHON) -m unittest discover -s tests -v

run:
	PORT=$(PORT) PYTHONPATH=. BASEX_BIN=$(BASEX) $(PYTHON) -m service.server
