import os
import ssl
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


def settings():
    if "DATABASE_URL_FILE" in os.environ:
        if "DATABASE_URL" in os.environ:
            raise ValueError("Set only one database URL source")
        raw = Path(os.environ["DATABASE_URL_FILE"]).read_text(encoding="utf-8").strip()
    elif "DATABASE_URL" in os.environ:
        raw = os.environ["DATABASE_URL"]
    else:
        return "postgresql+asyncpg://skillshare_owner@/skillshare?host=/var/run/postgresql", {"timeout": 2}
    try:
        url = make_url(raw)
        if (url.drivername not in {"postgresql", "postgresql+asyncpg"}
                or not url.username or not url.password or not url.host or not url.database
                or url.host.startswith("/") or url.query
                or (url.port is not None and not 1 <= url.port <= 65535)):
            raise ValueError
    except (ValueError, ArgumentError):
        raise ValueError("Set DATABASE_URL to postgresql://user:password@host/database without query options") from None
    context = ssl.create_default_context(cafile=os.getenv("DATABASE_CA_FILE") or None)
    return url.set(drivername="postgresql+asyncpg"), {"timeout": 5, "ssl": context}


url, options = settings()
external = "DATABASE_URL" in os.environ or "DATABASE_URL_FILE" in os.environ
engine = create_async_engine(url, poolclass=NullPool, connect_args=options)
