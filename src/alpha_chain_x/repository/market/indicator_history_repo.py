# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import func, literal_column, select

from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.sql_models.symbol_indicator_history import SymbolIndicatorHistory
from alpha_chain_x.infrastructure.logging.logger_factory import logger

MAX_CACHED_INDICATOR_TIMESTAMPS: int = 100000

class IndicatorHistoryRepo:
    from alpha_chain_x.models import SymbolIndicatorHistory
    orm_table = SymbolIndicatorHistory

    @classmethod
    async def fetch_raw_rows(
        cls,
        exchange: str,
        symbol: str,
        begin_ts: int,
        end_ts: int | None = None,
        limit: int = 50000
    ) -> list["SymbolIndicatorHistory"]:
        conditions = [
            cls.orm_table.exchange == exchange,
            cls.orm_table.symbol == symbol,
            cls.orm_table.kline_ts >= begin_ts,
        ]
        if end_ts is not None:
            conditions.append(cls.orm_table.kline_ts <= end_ts)

        stmt = (
            select(cls.orm_table)
            .where(*conditions)
            .order_by(cls.orm_table.interval, cls.orm_table.kline_ts)
            .limit(limit)
        )

        async with get_async_session() as session:
            res = await session.execute(stmt)
            rows = list(res.scalars().all())

        return rows

    @classmethod
    def get_time_bounds(cls):
        return (
            select(
                cls.orm_table.exchange,
                cls.orm_table.symbol,
                func.min(cls.orm_table.kline_ts).label("min_ts"),
                func.max(cls.orm_table.kline_ts).label("max_ts"),
                literal_column("'indicator'").label("source"),
            )
            .where(
                cls.orm_table.interval == KlineInterval.H4.value,
                cls.orm_table.adx.isnot(None),
                cls.orm_table.adx != 0,
            )
            .group_by(
                cls.orm_table.exchange,
                cls.orm_table.symbol,
            )
        )