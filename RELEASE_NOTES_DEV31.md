# CR7-DZ-Bot DEV-31 — operational acceptance gate

## Objective

DEV-31 upgrades CI from merely provisioning PostgreSQL to exercising the complete Alembic migration chain against a clean, disposable PostgreSQL 16 database before the unit and integration suites run. It also makes the release acceptance boundaries explicit.

## Changes

- GitHub Actions now supports `workflow_dispatch` in addition to push and pull-request triggers.
- The CI job provisions an isolated PostgreSQL 16 service named `cr7_test`.
- Before running migrations, CI parses `DATABASE_URL` and refuses to proceed unless it is PostgreSQL and the database name contains `test`.
- CI runs `alembic upgrade head` against the clean service database, then records `alembic current` and `alembic heads`.
- The full pytest suite runs after migrations, including the dedicated PostgreSQL concurrency/integrity fixtures from DEV-30.
- Compile checks now include `migrations/`; Ruff checks application, tests, and migration modules.
- No production credentials, real Telegram payment, customer balance credit, S7SH order creation, or production database migration is used by this workflow.

## Operational acceptance matrix

| Area | Automated evidence | Live/staging evidence still required |
|---|---|---|
| Migration chain | CI applies every revision to a clean PostgreSQL 16 database | Apply to a separate staging database only after backup and URL review |
| USD deposits | Unit and PostgreSQL race tests cover admin approval idempotency, override validation, and payment-fee persistence | Admin reviews an actual synthetic staging request end-to-end |
| Wallet and reservations | PostgreSQL tests cover ledger protection, concurrent approval, hold release, and idempotent final provider outcomes | Verify admin commands in a staging Telegram bot with synthetic records |
| Profit and liabilities | Unit/integration tests cover realized margin, payment fees, wallet available/held liabilities | Compare report output against independently prepared staging fixtures |
| Telegram admin commands | Full CI suite imports and tests handler policy where covered | Telegram API interaction and admin permissions require a staging bot token |
| S7SH | Live-order safety guards are tested | Provider status/finality contract still requires confirmation with S7SH; no live orders in DEV-31 |

## Release blockers

- Do not enable customer checkout or `S7SH_LIVE_ORDERS_ENABLED` for production as part of DEV-31.
- Do not point CI or tests at a production database. CI only uses its ephemeral `cr7_test` service.
- A green CI run is required before declaring the code acceptance suite passed. The local execution environment used to prepare this archive has no PostgreSQL server, `asyncpg`, `aiogram`, or Ruff and cannot reproduce the full CI job.
- Railway/VPS staging deployment, Telegram admin walkthrough, payment-provider verification, and S7SH contract confirmation are not performed by this code change.

## Local checks performed while preparing DEV-31

- `pytest -q --ignore=tests/test_process_lock.py --ignore=tests/test_safety.py -k 'not admin_commands_require_positive_decimal_telegram_id'`: **140 passed, 6 skipped, 1 deselected**.
- `python -m compileall -q bot tests migrations`: passed.
- `alembic heads`: single head `0013_deposit_payment_fees`.
- GitHub Actions YAML parse: passed.
- Full `pytest -q` was attempted but collection stopped because `asyncpg` and `aiogram` are unavailable in this runtime. Dependency installation could not reach the package index. Ruff and live PostgreSQL migrations were therefore not run locally.

## Outcome

DEV-31 provides an executable CI gate for the clean migration chain and full suite. It is not a production launch approval. Production purchasing remains locked pending a successful GitHub Actions run and the separate staging checks above.
