# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import time
from datetime import datetime
from typing import List, Optional, Tuple
from alpha_chain_x.db.database.session import asynccontextmanager, get_async_session
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SingleIntervalIndicators, SymbolIndicators
from alpha_chain_x.models.sql_models.kline_history import KlineHistory
from alpha_chain_x.models.sql_models.symbol_indicator_history import SymbolIndicatorHistory
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.exchange_enum import Exchange, Symbol
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.models.enums.backtest_enum import PREHEAT_MS, KlineInterval
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.common.factor_compute_service import FactorComputeService

ZERO_DEC = DECIMAL_ZERO
KLINE_PAGE_SIZE = 10000
INDICATOR_DB_BATCH_SIZE = 2000


def _pack_indicator_row(
    exchange: str,
    symbol: str,
    interval: KlineInterval,
    ts: int,
    ind: SingleIntervalIndicators
) -> SymbolIndicatorHistory:
    atr = ind.ATR
    atr_avg = ind.ATR_AVG
    kline_datetime = datetime.fromtimestamp(ts / 1000)

    return SymbolIndicatorHistory(
        exchange=exchange,
        symbol=symbol,
        interval=interval.value,
        kline_ts=ts,
        kline_datetime=kline_datetime,
        atr=atr,
        atr_avg=atr_avg,
        rsi24=ind.RSI_24,
        adx=ind.adx,
        plus_di=ind.plus_di,
        minus_di=ind.minus_di,
        price_change=ind.PRICE_CHANGE
    )


def row_to_dict(row: SymbolIndicatorHistory) -> dict:
    """高频直接使用字典存储，提高性能"""
    return {
        "exchange": row.exchange,
        "symbol": row.symbol,
        "interval": row.interval,
        "kline_ts": row.kline_ts,
        "kline_datetime": row.kline_datetime,
        "atr": row.atr,
        "atr_avg": row.atr_avg,
        "rsi24": row.rsi24,
        "adx": row.adx,
        "plus_di": row.plus_di,
        "minus_di": row.minus_di,
        "price_change": row.price_change
    }


async def get_full_range_m1_bars(
    exchange_val: str,
    symbol_val: str,
    start_ts: int,
    end_ts: int
) -> List[Kline]:
    """一次性读取区间内全部 M1 K 线"""
    async with get_async_session() as session:
        stmt = (
            select(KlineHistory)
            .where(
                KlineHistory.exchange == exchange_val,
                KlineHistory.symbol == symbol_val,
                KlineHistory.interval == KlineInterval.M1.value,
                KlineHistory.open_time >= start_ts,
                KlineHistory.open_time < end_ts
            )
            .order_by(KlineHistory.open_time.asc())
        )
        result = await session.execute(stmt)
        bars_orm = result.scalars().all()
        bars_dto = [bar.to_kline() for bar in bars_orm]
        logger.info(f"[{symbol_val}] 加载 M1 K 线 | 总数：{len(bars_dto)}，区间 {start_ts} ~ {end_ts}")
        return bars_dto


async def batch_save_indicators(
    exchange: str,
    symbol: str,
    rows: List[SymbolIndicatorHistory],
    db,
    batch_size: int = INDICATOR_DB_BATCH_SIZE
) -> int:
    """分批入库，唯一约束兜底；增量场景 rows 极少，不会大批量冲突"""
    total_insert = 0
    start_t = time.perf_counter()
    for i in range(0, len(rows), batch_size):
        chunk = rows[i:i + batch_size]
        dicts = [row_to_dict(r) for r in chunk]
        stmt = pg_insert(SymbolIndicatorHistory).values(dicts)
        stmt = stmt.on_conflict_do_nothing(index_elements=["exchange", "symbol", "interval", "kline_ts"])
        t0 = time.perf_counter()
        try:
            res = await db.execute(stmt)
            await db.commit()
            insert_cnt = res.rowcount
            skip_cnt = len(chunk) - insert_cnt
            total_insert += insert_cnt
            if skip_cnt > 0:
                logger.warning(f"[{symbol}] 并发同步冲突，子批次跳过 {skip_cnt} 条")
        except SQLAlchemyError as e:
            await db.rollback()
            logger.exception(f"[{symbol}] 入库批次 {i} 异常: {str(e)}")
            raise
        cost_ms = (time.perf_counter() - t0) * 1000
        logger.info(
            f"[{symbol}] 入库子批次：提交 {len(chunk)} 行，插入 {insert_cnt} 行，耗时 {cost_ms:.1f} ms"
        )
    total_cost = time.perf_counter() - start_t
    logger.info(f"[{symbol}] 批次入库完成，累计插入 {total_insert:,} 条，总耗时 {total_cost:.2f} s")
    return total_insert


async def get_last_indicator_ts(exchange: str, symbol: str, db) -> Optional[int]:
    stmt = select(SymbolIndicatorHistory.kline_ts).where(
        SymbolIndicatorHistory.exchange == exchange,
        SymbolIndicatorHistory.symbol == symbol
    ).order_by(SymbolIndicatorHistory.kline_ts.desc()).limit(1)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def get_kline_min_max_ts(exchange: str, symbol: str, db) -> Tuple[Optional[int], Optional[int]]:
    stmt = select(
        func.min(KlineHistory.open_time).label("min_ts"),
        func.max(KlineHistory.open_time).label("max_ts")
    ).where(
        KlineHistory.exchange == exchange,
        KlineHistory.symbol == symbol,
        KlineHistory.interval == KlineInterval.M1.value
    )
    row = await db.execute(stmt)
    data = row.one()
    return data.min_ts, data.max_ts


async def _get_indicator_query_range(
    exchange_val: str,
    symbol_val: str,
    start_ts: Optional[int],
    end_ts: Optional[int],
    now_ms: int,
) -> Tuple[int, int]:
    if start_ts is not None and end_ts is not None:
        real_start = start_ts - PREHEAT_MS
        logger.info(f"[{symbol_val}] 手动指定区间 | 业务区间 {start_ts} ~ {end_ts}，加载带预热区间 {real_start} ~ {end_ts}")
        return real_start, end_ts

    async with get_async_session() as temp_session:
        last_ind_ts = await get_last_indicator_ts(exchange_val, symbol_val, temp_session)
        if last_ind_ts is None:
            min_k_ts, max_k_ts = await get_kline_min_max_ts(exchange_val, symbol_val, temp_session)
            if min_k_ts is None or max_k_ts is None:
                raise ValueError(f"[{symbol_val}] K 线表无 M1 数据，无法全量计算因子")
            logger.info(f"[{symbol_val}] 首次全量初始化，区间 {min_k_ts} ~ {max_k_ts}")
            return min_k_ts, max_k_ts

        query_start = last_ind_ts - PREHEAT_MS
        query_end = now_ms
        logger.info(
            f"[{symbol_val}] 自动增量区间 | 最后指标时间 {last_ind_ts}，预热起点 {query_start}，截止 {now_ms}"
        )
        return query_start, query_end


@asynccontextmanager
async def managed_factor_service(symbol_val: str):
    calc_svc = FactorComputeService(symbol=symbol_val)
    try:
        yield calc_svc
    except Exception as e:
        logger.exception(f"[{symbol_val}] FactorComputeService 运行异常: {e}")
        raise
    finally:
        calc_svc.reset()
        logger.debug(f"[{symbol_val}] FactorComputeService reset，释放缓存")


async def calc_indicators_for_symbol(
    exchange: Exchange,
    symbol: Symbol,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
    db_batch_size: int = INDICATOR_DB_BATCH_SIZE,
) -> int:
    exchange_val = exchange.value if isinstance(exchange, Exchange) else exchange
    symbol_val = symbol.value if isinstance(symbol, Symbol) else symbol
    now_ms = int(time.time() * 1000)

    query_start, query_end = await _get_indicator_query_range(
        exchange_val=exchange_val,
        symbol_val=symbol_val,
        start_ts=start_ts,
        end_ts=end_ts,
        now_ms=now_ms,
    )

    full_m1_bars = await get_full_range_m1_bars(exchange_val, symbol_val, query_start, query_end)
    if not full_m1_bars:
        logger.warning(f"[{symbol_val}] 区间无 M1 K 线，直接退出")
        return 0

    logger.info(f"[{symbol_val}] 【正确性模式】全部K线送入因子计算，K线总数={len(full_m1_bars)}，不做任何预过滤裁剪")

    total_saved = 0
    async with managed_factor_service(symbol_val) as calc_svc:
        try:
            indicator_result_list = calc_svc.batch_calc_bars(full_m1_bars)
            logger.info(f"[{symbol_val}] 批量因子计算完成，生成指标快照总数：{len(indicator_result_list)}")

            all_indicator_rows: List[SymbolIndicatorHistory] = []
            skip_m1 = skip_h1 = skip_h4 = 0
            for sym_ind in indicator_result_list:
                if sym_ind.m1.timestamp > 0:
                    all_indicator_rows.append(_pack_indicator_row(exchange_val, symbol_val, KlineInterval.M1,
                                                                  sym_ind.m1.timestamp, sym_ind.m1))
                else:
                    skip_m1 += 1
                if sym_ind.h1.timestamp > 0:
                    all_indicator_rows.append(_pack_indicator_row(exchange_val, symbol_val, KlineInterval.H1,
                                                                  sym_ind.h1.timestamp, sym_ind.h1))
                else:
                    skip_h1 += 1
                if sym_ind.h4.timestamp > 0:
                    all_indicator_rows.append(_pack_indicator_row(exchange_val, symbol_val, KlineInterval.H4,
                                                                  sym_ind.h4.timestamp, sym_ind.h4))
                else:
                    skip_h4 += 1

            logger.info(
                f"[{symbol_val}] 无效指标跳过 M1:{skip_m1} H1:{skip_h1} H4:{skip_h4}，待打包总行数：{len(all_indicator_rows)}")

            async with get_async_session() as write_session:
                total_saved = await batch_save_indicators(
                    exchange=exchange_val,
                    symbol=symbol_val,
                    rows=all_indicator_rows,
                    db=write_session,
                    batch_size=db_batch_size
                )
        except Exception as e:
            logger.exception(f"[{symbol_val}] calc_indicators_for_symbol 异常: {e}")
            raise

    logger.info(f"✅ [{symbol_val}] 【全量重建｜正确率优先】因子入库完成，真实入库总数：{total_saved:,}")
    return total_saved


async def verify_append_single_bar_calc_logic(
    exchange: str,
    symbol: str,
    verify_start_ts: int,
    verify_end_ts: int,
    db_batch_size: int = INDICATOR_DB_BATCH_SIZE,
) -> None:
    logger.info(f"===== 单根逐 K 线校验模式 [{symbol}] {verify_start_ts} ~ {verify_end_ts} =====")
    calc_start, calc_end = await _get_indicator_query_range(
        exchange_val=exchange,
        symbol_val=symbol,
        start_ts=verify_start_ts,
        end_ts=verify_end_ts,
        now_ms=int(time.time() * 1000)
    )
    full_m1 = await get_full_range_m1_bars(exchange, symbol, calc_start, calc_end)
    if not full_m1:
        logger.warning(f"[{symbol}] 校验区间无 M1 数据，退出")
        return

    calc_svc = FactorComputeService(symbol=symbol)
    total_m1_bar = 0
    valid_h4_count = 0
    sample_print_limit = 10
    all_batch_rows: List[SymbolIndicatorHistory] = []
    total_inserted = 0
    start_total = time.perf_counter()

    for bar in full_m1:
        total_m1_bar += 1
        sym_ind: SymbolIndicators = calc_svc.append_single_bar(bar)

        if total_m1_bar <= sample_print_limit:
            log_msg = [f"【第 {total_m1_bar} 根 M1 ts={bar.open_time}】"]
            m = sym_ind.m1
            if m.timestamp > 0:
                log_msg.append(f"M1 RSI24={m.RSI_24:.4f} ATR={m.ATR:.4f} ADX={m.adx_result.adx:.4f}")
            h1 = sym_ind.h1
            if h1.timestamp > 0:
                log_msg.append(f"H1 RSI24={h1.RSI_24:.4f} ATR={h1.ATR:.4f} ADX={h1.adx_result.adx:.4f}")
            h4 = sym_ind.h4
            if sym_ind.h4.timestamp > 0:
                valid_h4_count += 1
                log_msg.append(f"H4 RSI24={h4.RSI_24:.4f} ATR={h4.ATR:.4f} ADX={h4.adx_result.adx:.4f}")
            logger.info(" ".join(log_msg))

        if sym_ind.m1.timestamp > 0:
            all_batch_rows.append(_pack_indicator_row(exchange, symbol, KlineInterval.M1, sym_ind.m1.timestamp, sym_ind.m1))
        if sym_ind.h1.timestamp > 0:
            all_batch_rows.append(_pack_indicator_row(exchange, symbol, KlineInterval.H1, sym_ind.h1.timestamp, sym_ind.h1))
        if sym_ind.h4.timestamp > 0:
            all_batch_rows.append(_pack_indicator_row(exchange, symbol, KlineInterval.H4, sym_ind.h4.timestamp, sym_ind.h4))

        if len(all_batch_rows) >= db_batch_size:
            async with get_async_session() as write_db:
                insert_cnt = await batch_save_indicators(exchange, symbol, all_batch_rows, write_db, db_batch_size)
                total_inserted += insert_cnt
                all_batch_rows.clear()

    if all_batch_rows:
        async with get_async_session() as write_db:
            insert_cnt = await batch_save_indicators(exchange, symbol, all_batch_rows, write_db, db_batch_size)
            total_inserted += insert_cnt

    calc_svc.reset()
    total_cost = time.perf_counter() - start_total
    logger.info(
        f"===== 校验完成 [{symbol}] 总 M1:{total_m1_bar} | 有效 H4:{valid_h4_count} |"
        f"入库:{total_inserted} 条 | 总耗时:{total_cost:.2f} s ====="
    )