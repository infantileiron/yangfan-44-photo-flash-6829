import json
from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id, utcnow


class DatasetRows(TypeDecorator):
    """Preserve Python's round-trip float representation across database engines."""

    impl = Text().with_variant(LONGTEXT(), "mysql")
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    def process_result_value(self, value, dialect):
        return json.loads(value)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    checksum: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    rows: Mapped[list] = mapped_column(DatasetRows())
    author: Mapped[str] = mapped_column(String(160))
    # import：经 CSV 接口登记的原始读数批；withdrawal_recompute：撤回后
    # 用剩余读数物化的重算输入（内部产物，不参与撤回命中快照的全库扫描）。
    origin: Mapped[str] = mapped_column(String(30), default="import", server_default="import")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
