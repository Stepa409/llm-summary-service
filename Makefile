.PHONY: install run lint format test check demo

install:
	python -m pip install -e ".[dev]"

run:
	uvicorn llm_summary_service.main:app --reload

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

test:
	pytest

check: lint test
	python -m compileall -q src

demo:
	python scripts/demo.py
