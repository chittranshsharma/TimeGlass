"""Trusted checkout state: in-memory feasibility mode or isolated PostgreSQL schema."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema


class CheckoutState(Protocol):
    def seen(self, event_id: str) -> bool: ...
    def record(self, event_id: str, order_id: str) -> None: ...
    def duplicates(self) -> list[str]: ...
    def count(self, order_id: str) -> int: ...


class MemoryState:
    def __init__(self) -> None:
        self.events: set[str] = set()
        self.orders: dict[str, int] = {}

    def seen(self, event_id: str) -> bool:
        return event_id in self.events

    def record(self, event_id: str, order_id: str) -> None:
        self.events.add(event_id)
        self.orders[order_id] = self.orders.get(order_id, 0) + 1

    def duplicates(self) -> list[str]:
        return sorted(order for order, count in self.orders.items() if count > 1)

    def count(self, order_id: str) -> int:
        return self.orders.get(order_id, 0)


@contextmanager
def fixture_state(database_url: str | None = None) -> Iterator[CheckoutState]:
    if database_url is None:
        yield MemoryState()
        return
    url = make_url(database_url)
    if (
        url.drivername != "postgresql+psycopg"
        or not url.database
        or not url.database.endswith(("_test", "_fixture"))
    ):
        raise ValueError(
            "fixture URL must name an explicitly disposable PostgreSQL database ending _test or _fixture"
        )
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    schema = "tg_run_" + uuid4().hex
    metadata = MetaData(schema=schema)
    receipts = Table(
        "receipts",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("event_id", String(100), nullable=False),
        Column("order_id", String(100), nullable=False),
    )

    class PostgreSQLState:
        def count(self, order_id: str) -> int:
            with engine.connect() as connection:
                return int(
                    connection.scalar(
                        select(func.count()).select_from(receipts).where(receipts.c.order_id == order_id)
                    )
                    or 0
                )

        def seen(self, event_id: str) -> bool:
            with engine.connect() as connection:
                return (
                    connection.scalar(
                        select(func.count()).select_from(receipts).where(receipts.c.event_id == event_id)
                    )
                    != 0
                )

        def record(self, event_id: str, order_id: str) -> None:
            with engine.begin() as connection:
                connection.execute(receipts.insert().values(event_id=event_id, order_id=order_id))

        def duplicates(self) -> list[str]:
            with engine.connect() as connection:
                return list(
                    connection.scalars(
                        select(receipts.c.order_id)
                        .group_by(receipts.c.order_id)
                        .having(func.count() > 1)
                        .order_by(receipts.c.order_id)
                    )
                )

    created = False
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
            metadata.create_all(connection)
        created = True
        yield PostgreSQLState()
    finally:
        try:
            if created:
                with engine.begin() as connection:
                    connection.execute(DropSchema(schema, cascade=True))
        finally:
            engine.dispose()
