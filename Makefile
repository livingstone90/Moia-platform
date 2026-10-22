.PHONY: install api dashboard test eval seed docker

install:        ## install everything for local development
	pip install -e ".[dashboard,dev]"

api:            ## run the API on http://localhost:8000 (docs at /docs)
	uvicorn ledger.api.main:app --reload --port 8000 --env-file .env

dashboard:      ## run the dashboard on http://localhost:8501
	streamlit run dashboard/app.py

test:
	pytest -q

eval:           ## score the active models against the sample answer keys
	python scripts/evaluate_models.py

seed:
	python scripts/seed_database.py --reset

docker:
	docker compose up --build
