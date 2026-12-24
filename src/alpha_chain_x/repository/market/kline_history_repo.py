# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.sql_models.kline_history import KlineHistory

class KlineHistoryRepo:
    orm_table = KlineHistory

    @classmethod
    async def find_klines(
        cls,
        session: AsyncSession,
        exchange: str,
        symbol: str,
        interval: KlineInterval,
        start_time: int,
        end_time: int,
        limit: int | None = None,
    ) -> list[KlineHistory]:
        """按交易所/交易对/周期查询 [start_time, end_time) 区间的K线，按 open_time 升序；无数据返回空列表"""
        stmt = (
            select(cls.orm_table)
            .where(
                cls.orm_table.exchange == exchange,
                cls.orm_table.symbol == symbol,
                cls.orm_table.interval == interval,
                cls.orm_table.open_time >= start_time,
                cls.orm_table.open_time < end_time,
            )
            .order_by(cls.orm_table.open_time)
        )
        if limit is not None:
            stmt = stmt.limit(limit)

        result = await session.execute(stmt)
        rows = result.scalars().all()

        return list(rows)

    @classmethod
    def get_time_bounds(cls):
        stmt = select(
            cls.orm_table.exchange,
            cls.orm_table.symbol,
            func.min(cls.orm_table.open_time).label("min_ts"),
            func.max(cls.orm_table.open_time).label("max_ts"),
            literal_column("'kline'").label("source"),
        ).group_by(cls.orm_table.exchange, cls.orm_table.symbol, cls.orm_table.interval)
        return stmt