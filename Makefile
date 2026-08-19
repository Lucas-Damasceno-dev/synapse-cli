.PHONY: all install test clean run

all: install

install:
	pip install -e .

test:
	pytest -v

clean:
	rm -rf build/ dist/ *.egg-info .pytest_cache .synapse __pycache__ synapse/__pycache__ tests/__pycache__
