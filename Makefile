.PHONY: install test run run-batch benchmark clean
install:
	python -m pip install -e .
test:
	python -m unittest discover -s tests -v
run:
	PYTHONPATH=src python -m yubi_challenge.cli --bond sample/bond.json --curve sample/curve.json --demand-csv sample/demand.csv --output output.json
run-batch:
	PYTHONPATH=src python -m yubi_challenge.cli --batch-json sample/batch_bonds.json --curve sample/curve.json --output batch_output.json
benchmark:
	PYTHONPATH=src python benchmarks/benchmark.py
clean:
	rm -f output.json batch_output.json
