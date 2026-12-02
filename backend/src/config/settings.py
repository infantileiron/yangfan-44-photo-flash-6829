import os
from pathlib import Path

from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_database_url = os.environ["DATABASE_URL"]
if _database_url.startswith("sqlite"):
    # 测试/轻量环境可能用文件或内存 SQLite；放开同线程限制并给写事务足够忙等。
    engine = create_engine(
        _database_url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
else:
    engine = create_engine(_database_url, pool_pre_ping=True, pool_recycle=240)
Session = sessionmaker(engine, expire_on_commit=False)
redis = Redis.from_url(os.environ["REDIS_URL"], socket_timeout=3, socket_connect_timeout=3)
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ISSUER = os.environ["JWT_ISSUER"]
ARTIFACTS = Path(os.getenv("ARTIFACTS_DIR", "/artifacts"))
SEED_DEMO = os.getenv("SEED_DEMO", "false").lower() == "true"
