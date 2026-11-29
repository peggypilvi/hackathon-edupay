.PHONY: up down test openapi
up:
	docker compose up --build

down:
	docker compose down

test:
	docker compose run --rm --no-deps api python -m pytest
	docker compose run --rm --no-deps web npm run build

openapi:
	docker compose run --rm --no-deps -T api python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))'
