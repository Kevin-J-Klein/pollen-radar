.PHONY: setup fixtures load-test load-initial load-daily test build docs \
        db-setup db-load-initial db-load-daily db-build db-docs fabric-build

setup:            ## create venv and install dependencies
	python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

fixtures:         ## regenerate synthetic test files
	python scripts/make_fixtures.py

load-test:        ## bronze from fixtures (offline)
	python -m ingestion.load_duckdb --mode initial --source fixtures --db data/ci.duckdb

load-initial:     ## bronze from MeteoSwiss: historical + recent
	python -m ingestion.load_duckdb --mode initial

load-daily:       ## bronze from MeteoSwiss: recent only
	python -m ingestion.load_duckdb --mode daily

test:             ## full offline run, same as CI
	$(MAKE) fixtures load-test && cd dbt && dbt build --profiles-dir . --target ci

build:            ## dbt build on real data (DuckDB)
	cd dbt && dbt build --profiles-dir . --target dev

docs:             ## dbt docs with lineage graph
	cd dbt && dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .

fabric-build:     ## dbt build against the Fabric Warehouse (az login first)
	cd dbt && dbt build --profiles-dir . --target fabric

# --- Databricks (reads credentials from .env) --------------------------------------------
ENV = set -a && . ./.env && set +a &&

db-setup:         ## install Databricks dependencies
	pip install -r requirements-databricks.txt

db-load-initial:  ## MeteoSwiss -> landing volume -> bronze (historical + recent)
	$(ENV) python -m ingestion.load_databricks --mode initial

db-load-daily:    ## MeteoSwiss -> landing volume -> bronze (recent only)
	$(ENV) python -m ingestion.load_databricks --mode daily

db-build:         ## dbt build on Databricks
	$(ENV) cd dbt && dbt build --profiles-dir . --target databricks

db-docs:          ## dbt docs from Databricks
	$(ENV) cd dbt && dbt docs generate --profiles-dir . --target databricks && dbt docs serve --profiles-dir .
