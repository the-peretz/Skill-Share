from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


engine = create_async_engine(
    "postgresql+asyncpg://postgres@/skillshare?host=/var/run/postgresql",
    poolclass=NullPool,
    connect_args={"timeout": 2},
)
