PYTHON ?= python

.PHONY: install dataset benchmark summarize check

install:
	$(PYTHON) -m pip install -r requirements.txt

dataset:
	$(PYTHON) scripts/download_dataset.py

benchmark:
	$(PYTHON) scripts/run_all.py --platform all

summarize:
	$(PYTHON) scripts/summarize.py

check:
	$(PYTHON) -m compileall -q benchmark scripts
	$(PYTHON) -c "import benchmark.config, benchmark.metrics, benchmark.runner, benchmark.workloads"
