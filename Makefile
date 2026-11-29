.PHONY: up down test test-mocks openapi
up:
	docker compose up --build

down:
	docker compose down

test:
	docker compose run --rm --no-deps api python -m pytest
	docker compose run --rm --no-deps web npm run build

openapi:
	docker compose run --rm --no-deps -T api python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))'

test-mocks:
	PYTHONPATH=backend python3 -m unittest discover -s tests/contract -p test_mock_cases.py
