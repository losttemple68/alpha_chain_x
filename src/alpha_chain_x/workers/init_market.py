# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import argparse
import asyncio
import sys
from pathlib import Path
from sqlalchemy import delete

from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session, init_async_database
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.exchange_enum import Exchange, Symbol
from alpha_chain_x.models.enums.backtest_enum import KlineInterval, MarketDataType
from alpha_chain_x.models.enums.meta import StrategyType
from alpha_chain_x.models.sql_models.kline_history import KlineHistory
from alpha_chain_x.models.sql_models.strategy_model import StrategyModel
from alpha_chain_x.models.sql_models.symbol_indicator_history import SymbolIndicatorHistory
from alpha_chain_x.services.external.market_data.binance_download import BinanceKlineDownloadService
from alpha_chain_x.utils.strategy.indicator_factor_tools import calc_indicators_for_symbol

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

async def init_strategy_model() -> None:
    """初始化/更新策略模板基础配置"""
    async with get_async_session() as session:
        for meta in StrategyType.values():
            strategy_model = await async_find_by_fields(
                model_class=StrategyModel,
                session=session,
                code=meta.code,
            )
            if not strategy_model:
                new_strategy = StrategyModel(
                    code=meta.code,
                    label=meta.label,
                    description=meta.description,
                    params_schema=meta.params_schema,
                )
                session.add(new_strategy)
                logger.info(f"✅ 新增策略模板 code={meta.code}")
            else:
                logger.info(f"✅ 更新策略模板 code={meta.code}")
                strategy_model.label = meta.label
                strategy_model.description = meta.description
                strategy_model.params_schema = meta.params_schema
        await session.commit()

async def clear_market_data(symbol: Symbol) -> None:
    """清空指定交易对 M1 历史K线数据"""
    logger.info(f"🧹 清空历史K线 | symbol={symbol.value}")
    await _clear_old_data(symbol, KlineInterval.M1, Exchange.BINANCE)


async def _clear_old_data(symbol: Symbol, interval: KlineInterval, exchange: Exchange) -> None:
    """清空指定交易对、周期、交易所 KlineHistory"""
    logger.info(
        f"🧹 删除K线 | exchange={exchange.value}, symbol={symbol.value}, interval={interval.value}"
    )
    async with get_async_session() as session:
        stmt = (
            KlineHistory.__table__.delete()
            .where(
                KlineHistory.exchange == exchange.value,
                KlineHistory.symbol == symbol.value,
                KlineHistory.interval == interval.value,
            )
        )
        await session.execute(stmt)
        await session.commit()


async def download_binance_kline_1m(symbol: Symbol) -> None:
    """下载币安 1m K线增量同步到今日"""
    async with get_async_session() as session:
        service = BinanceKlineDownloadService(session)
        service.interval = KlineInterval.M1
        await service.incr_sync_to_today(
            symbol=symbol,
            data_type=MarketDataType.KLINE,
        )
    logger.info("✅ 币安历史K线同步完成")


async def init_market_data(symbol: Symbol) -> None:
    """初始化行情数据入口"""
    await download_binance_kline_1m(symbol)


async def init_indicator_data(symbol: Symbol, start_ts: int, end_ts: int) -> None:
    """清空该交易对指标历史，重新计算指标"""
    async with get_async_session() as session:
        stmt = (
            delete(SymbolIndicatorHistory)
            .where(SymbolIndicatorHistory.symbol == symbol.value)
        )
        await session.execute(stmt)
        await session.commit()

    await calc_indicators_for_symbol(
        Exchange.BINANCE,
        symbol,
        start_ts,
        end_ts + 100,
    )
    logger.info(f"✅ 指标重算完成 | symbol={symbol.value}, start_ts={start_ts}, end_ts={end_ts}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="数据库初始化脚本")
    parser.add_argument("--market", action="store_true", help="初始化行情K线数据")
    parser.add_argument("--symbol", default="BTCUSDT", help="交易对，例如 BTCUSDT")
    parser.add_argument("--clear", action="store_true", help="清空指定交易对 M1 K线")
    parser.add_argument("--indicator", action="store_true", help="计算指标因子")
    parser.add_argument("--start-ts", type=int, default=1790784000000, help="指标起始时间戳(ms)")
    parser.add_argument("--end-ts", type=int, default=1793462400000, help="指标结束时间戳(ms)")
    return parser.parse_args()


async def init_once(args: argparse.Namespace) -> None:
    try:
        symbol = Symbol(args.symbol)
    except ValueError:
        logger.error(f"❌ 非法交易对: {args.symbol}")
        return

    if args.clear:
        await clear_market_data(symbol)

    if args.market:
        await init_market_data(symbol)

    if args.indicator:
        await init_indicator_data(symbol, args.start_ts, args.end_ts)


if __name__ == "__main__":
    args = parse_args()
    _ = init_async_database()
    asyncio.run(init_once(args))
