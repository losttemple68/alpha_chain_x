# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.exchange_enum import Symbol
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline, KlineData
from alpha_chain_x.models.sql_models.kline_history import KlineHistory
from alpha_chain_x.repository.market.kline_history_repo import KlineHistoryRepo

def build_kline_data(
    symbol: str,
    interval: KlineInterval,
    start_time: int,
    end_time: int,
    rows: list[KlineHistory],
) -> KlineData:
    """ORM 行 -> KlineData（纯函数，便于单测/复用）"""
    kline_items = [
        Kline(
            open_time=item.open_time,
            close_time=item.close_time,
            open=item.open,
            high=item.high,
            low=item.low,
            close=item.close,
            volume=item.volume,
        )
        for item in rows
    ]
    return KlineData(
        symbol=Symbol(symbol),
        interval=interval,
        start_ts=start_time,
        end_ts=end_time,
        data=kline_items,
    )


async def get_kline_from_db(
    session: AsyncSession,
    exchange: str,
    symbol: str,
    start_time: int,
    end_time: int,
    interval: KlineInterval = KlineInterval.M1,
) -> Optional[KlineData]:
    """从数据库获取K线数据；无数据返回 None"""
    try:
        rows = await KlineHistoryRepo.find_klines(
            session=session,
            exchange=exchange,
            symbol=symbol,
            interval=interval,
            start_time=start_time,
            end_time=end_time,
        )
        if not rows:
            logger.warning(
                f"数据库中未找到K线数据 | exchange={exchange} symbol={symbol} "
                f"interval={interval} start_time={start_time} end_time={end_time}"
            )
            return None

        return build_kline_data(symbol, interval, start_time, end_time, rows)
    except Exception as e:
        logger.exception(f"获取K线失败: {e}")
        return None