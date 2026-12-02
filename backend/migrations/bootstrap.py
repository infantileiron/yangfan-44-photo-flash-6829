"""Initial schema for a fresh Compose volume, plus lightweight idempotent upgrades."""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run
from src.models.withdrawal import Withdrawal, WithdrawalState

SCHEMA = (Account, Dataset, Run, Review, Event, WithdrawalState, Withdrawal)

# 旧库升级时需要补到既有表上的列：表名 -> {列名: 列定义 DDL 片段}。
ADDED_COLUMNS = {
    "runs": {
        "source_run_id": "VARCHAR(36)",
        "withdrawal_epoch": "INTEGER",
    },
    "datasets": {
        "origin": "VARCHAR(30) NOT NULL DEFAULT 'import'",
    },
}


def _ensure_columns(engine):
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in ADDED_COLUMNS.items():
            if table not in table_names:
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, ddl_type in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl_type}"))
        if "runs" in table_names:
            indexes = {index["name"] for index in inspector.get_indexes("runs")}
            if "ix_runs_source_run_id" not in indexes:
                try:
                    conn.execute(text("CREATE INDEX ix_runs_source_run_id ON runs (source_run_id)"))
                except Exception:
                    pass


def _ensure_state_rows(engine):
    with engine.begin() as conn:
        if "withdrawal_state" in inspect(engine).get_table_names():
            exists = conn.execute(text("SELECT id FROM withdrawal_state WHERE id = 'default'")).first()
            if not exists:
                conn.execute(
                    WithdrawalState.__table__.insert().values(id="default", epoch=0)
                )


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    _ensure_columns(engine)
    _ensure_state_rows(engine)
