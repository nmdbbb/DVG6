# Mọi lệnh chạy trong Docker: máy chỉ cần git + Docker + make.
# Recipe chỉ gọi `docker compose`, không dùng cú pháp riêng của bash, nên chạy được cả trên Windows.

COMPOSE := docker compose
ETL     := $(COMPOSE) run --rm $(RUN_FLAGS) etl
SOURCE  ?=
# live | mock. Để trống thì lấy SOURCE_MODE trong .env, không có thì live.
SOURCE_MODE ?=
# Chọn một năm VAERS khi ingest một connector riêng; bỏ trống thì connector mặc định 2021.
VAERS_YEAR ?=
# Ngày snapshot VAERS; bỏ trống để chọn snapshot mới nhất trong manifest.
VAERS_SNAPSHOT_AS_OF ?=
# CI đặt RUN_FLAGS=-T (không có TTY)
RUN_FLAGS ?=
# Người tải file vào data/landing (make landing-register). Để trống thì lấy git user.name.
BY ?= $(shell git config user.name)

ifneq ($(SOURCE_MODE),)
MODE_ENV := -e SOURCE_MODE=$(SOURCE_MODE)
endif
ifneq ($(VAERS_YEAR),)
VAERS_YEAR_ENV := -e VAERS_YEAR=$(VAERS_YEAR)
endif
ifneq ($(VAERS_SNAPSHOT_AS_OF),)
VAERS_SNAPSHOT_ENV := -e VAERS_SNAPSHOT_AS_OF=$(VAERS_SNAPSHOT_AS_OF)
VAERS_SNAPSHOT_ARG := --snapshot-as-of $(VAERS_SNAPSHOT_AS_OF)
endif
ETL_INGEST := $(COMPOSE) run --rm $(RUN_FLAGS) $(MODE_ENV) $(VAERS_YEAR_ENV) $(VAERS_SNAPSHOT_ENV) etl

.PHONY: help up down build migrate ingest transform quality test lint users dashboard all reset lineage demo-break psql logs mock mock-check landing-register landing-verify landing-fetch landing-upload publish load-analysis

help:
	@echo make up         - khoi dong Postgres, cho healthy, build image Python
	@echo make migrate    - ap dung migration chua chay + cap quyen role
	@echo make ingest SOURCE=vaers - nap ca 6 nam VAERS (3 bang moi nam)
	@echo make ingest SOURCE=vaers VAERS_YEAR=2026 VAERS_SNAPSHOT_AS_OF=YYYY-MM-DD - nap snapshot cu the
	@echo make ingest SOURCE=vaers_data VAERS_YEAR=2022 - nap rieng mot connector/nam
	@echo make ingest     - chay toan bo connector san pham, SOURCE_MODE=live/mock; source_demo chi la fixture CI: make ingest SOURCE=source_demo
	@echo make landing-register SOURCE=vaers - ghi sha256 file tai tay trong data/landing vao docs/sources_landing.md
	@echo make landing-register SOURCE=vaers VAERS_SNAPSHOT_AS_OF=YYYY-MM-DD - dang ky snapshot va cap nhat manifest
	@echo make landing-verify   - kiem lai sha256 moi file da dang ky, exit 1 neu lech
	@echo make landing-fetch    - tai file nguon tai tay tu GitHub Release ve data/landing
	@echo make landing-upload SOURCE=vaers - day file da dang ky len GitHub Release (can gh)
	@echo make mock       - chay mock server tai http://localhost:8001
	@echo make mock-check - ingest live roi mock, so khop so dong va _row_hash
	@echo make transform  - dbt run: staging, core, analytics
	@echo make quality    - dbt test + quality rules, exit 1 neu co check error fail
	@echo make load-analysis - nap ket qua A3/A5/mo hinh tu analysis/results vao analytics
	@echo make test       - pytest
	@echo make dashboard  - chay api :8000 + web :5173
	@echo make all        - up, migrate, ingest, transform, quality
	@echo make reset      - xoa sach warehouse roi dung lai tu so khong
	@echo make lineage    - dbt docs tai http://localhost:8080
	@echo make demo-break - co tinh lam hong du lieu de chung minh quality chan pipeline
	@echo make publish    - day core+analytics+meta tu local len kho dung chung

up:
	$(COMPOSE) up -d --wait db mock_server
	$(COMPOSE) build etl

down:
	$(COMPOSE) --profile cli --profile tools down

build:
	$(COMPOSE) build etl web

migrate:
	$(ETL) python -m scripts.migrate

# Ingest luôn kiểm checksum file tải tay trước: file bị sửa thì dừng, không nạp.
ingest: landing-verify
ifeq ($(SOURCE),)
	$(ETL_INGEST) python -m ingestion.cli run-all
else ifeq ($(SOURCE),vaers)
	$(ETL_INGEST) python -m ingestion.cli run-vaers-all $(VAERS_SNAPSHOT_ARG)
else
	$(ETL_INGEST) python -m ingestion.cli run --source $(SOURCE)
endif

landing-register:
ifeq ($(SOURCE),)
	$(error Thieu SOURCE, vi du: make landing-register SOURCE=vaers)
endif
	$(ETL) python -m scripts.landing register --source $(SOURCE) --by "$(BY)" $(if $(filter vaers,$(SOURCE)),$(VAERS_SNAPSHOT_ARG))

landing-verify:
	$(ETL) python -m scripts.landing verify $(if $(SOURCE),--only $(SOURCE))

# Lay file nguon tai tay ve may minh. Repo public nen khong can dang nhap.
landing-fetch:
	$(ETL) python -m scripts.landing fetch $(if $(SOURCE),--only $(SOURCE))

# Chi nguoi da tai tay chay. Muon token tu gh tren may host, khong luu vao image.
landing-upload:
ifeq ($(SOURCE),)
	$(error Thieu SOURCE, vi du: make landing-upload SOURCE=vaers)
endif
	$(COMPOSE) run --rm $(RUN_FLAGS) -e GH_TOKEN=$(shell gh auth token) etl 		python -m scripts.landing upload --source $(SOURCE)

mock:
	$(COMPOSE) up -d --wait mock_server
	@echo Mock server: http://localhost:8001

# Nghiem thu duong du phong: hai lo phai trung so dong va tap _row_hash.
mock-check:
	$(MAKE) ingest SOURCE=$(or $(SOURCE),source_demo) SOURCE_MODE=live
	$(MAKE) ingest SOURCE=$(or $(SOURCE),source_demo) SOURCE_MODE=mock
	$(ETL) python -m scripts.compare_batches --source $(or $(SOURCE),source_demo)

transform:
	$(ETL) dbt run

quality:
	$(ETL) python -m quality.runner --with-dbt

# Nap ket qua phan tich (A3, A5, mo hinh) tu analysis/results/ vao analytics. Xem docs/analysis_results_contract.md.
load-analysis:
	$(ETL) python -m api.load_analysis_results

test:
	$(ETL) pytest -q

lint:
	$(ETL) ruff check .
	$(ETL) black --check .

users:
	$(ETL) python -m api.seed_users

dashboard:
	$(COMPOSE) up -d --build --wait api uc8_worker web
	@echo Dashboard: http://localhost:5173  -  API docs: http://localhost:8000/docs

all: up migrate ingest transform quality

# Kho dung chung chi nhan du lieu qua day; moi lenh khac van chay tren warehouse local.
publish:
	$(ETL) python -m scripts.publish $(if $(DRY_RUN),--dry-run,)

reset: up
	$(ETL) python -m scripts.reset_db
	$(MAKE) migrate ingest transform quality

lineage:
	$(COMPOSE) run --rm --service-ports etl sh -c "dbt docs generate && dbt docs serve --host 0.0.0.0 --port 8080 --no-browser"

demo-break:
	$(ETL) python -m scripts.demo_break

psql:
	$(COMPOSE) exec db psql -U qtdl -d qtdl

logs:
	$(COMPOSE) logs -f api web
