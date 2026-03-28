.PHONY: up down build test logs shell-gateway shell-db psql redis-cli clean

# ── Stack ─────────────────────────────────────────────────────────
up:
	docker compose up --build -d
	@echo ""
	@echo "  NutriAPI is starting up."
	@echo "  Gateway:  http://localhost:8000"
	@echo "  API docs: http://localhost:8000/docs"
	@echo "  Health:   http://localhost:8000/health"
	@echo ""

down:
	docker compose down

build:
	docker compose build --no-cache

restart:
	docker compose restart

# ── Logs ──────────────────────────────────────────────────────────
logs:
	docker compose logs -f

logs-gateway:
	docker compose logs -f api-gateway

logs-parser:
	docker compose logs -f parser-service

logs-nutrition:
	docker compose logs -f nutrition-service

# ── Tests ─────────────────────────────────────────────────────────
test:
	python3 run_tests.py

test-watch:
	@which watchexec > /dev/null || (echo "install watchexec: cargo install watchexec-cli" && exit 1)
	watchexec -e py python3 run_tests.py

# ── Shells ────────────────────────────────────────────────────────
shell-gateway:
	docker compose exec api-gateway /bin/sh

shell-parser:
	docker compose exec parser-service /bin/sh

shell-nutrition:
	docker compose exec nutrition-service /bin/sh

psql:
	docker compose exec postgres psql -U nutriapi -d nutriapi

redis-cli:
	docker compose exec redis redis-cli

# ── Smoke tests ───────────────────────────────────────────────────
smoke:
	@echo "Testing single food..."
	curl -s -X POST http://localhost:8000/v1/nutrition/analyze \
	  -H "Content-Type: application/json" \
	  -d '{"input":"grilled chicken breast","portion":{"amount":150,"unit":"g"}}' \
	  | python3 -m json.tool
	@echo ""
	@echo "Testing recipe..."
	curl -s -X POST http://localhost:8000/v1/nutrition/recipe \
	  -H "Content-Type: application/json" \
	  -d '{"recipe_name":"chicken and rice bowl","servings":1,"ingredients":[{"input":"cooked chicken breast","portion":{"amount":200,"unit":"g"}},{"input":"white rice","portion":{"amount":180,"unit":"g"}}]}' \
	  | python3 -m json.tool

health:
	curl -s http://localhost:8000/health | python3 -m json.tool

# ── Clean ─────────────────────────────────────────────────────────
clean:
	docker compose down -v --remove-orphans
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
