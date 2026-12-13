.PHONY: build install test run run-batch benchmark clean

build:
	python -m compileall -q src

install:
	python -m pip install -e .

test: build
	PYTHONPATH=src python -m unittest discover -s tests -v

run: build
	PYTHONPATH=src python -m yubi_challenge.cli --bond sample/bond.json --curve sample/curve.json --demand-csv sample/demand.csv --output output.json

run-batch: build
	PYTHONPATH=src python -m yubi_challenge.cli --batch-json sample/batch_bonds.json --curve sample/curve.json --output batch_output.json

benchmark: build
	PYTHONPATH=src python benchmarks/benchmark.py

clean:
	rm -f output.json batch_output.json
	rm -rf build dist *.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
