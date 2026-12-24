# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Optional, Type, Dict, Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.models.sql_models.api_profit_daily import ApiProfitDaily
from alpha_chain_x.models.sql_models.api_profit_summary import ApiProfitSummary
from alpha_chain_x.models.sql_models.strategy_profit_daily import StrategyProfitDaily
from alpha_chain_x.models.sql_models.strategy_profit_summary import StrategyProfitSummary
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.common_utils import get_today_start


async def get_or_create_daily_snapshot(
    session: AsyncSession,
    model_class: Type[ApiProfitDaily | StrategyProfitDaily],
    filters: Dict[str, Any],
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Optional[ApiProfitDaily | StrategyProfitDaily]:
    try:
        today = get_today_start()

        today_record = await async_find_by_fields(
            model_class=model_class,
            session=session,
            date=today,
            **filters,
        )
        if today_record:
            return today_record

        last_record = await async_find_by_fields(
            model_class=model_class,
            session=session,
            order_by=["-date"],
            **filters,
        )

        daily_record = model_class(
            **filters,
            **(extra_fields or {}),
            date=today,
        )
        daily_record.init_value()

        # 从昨日记录继承全部累计字段，包含核算盈亏
        if last_record:
            daily_record.total_profit_loss = last_record.total_profit_loss
            daily_record.total_trading_fee = last_record.total_trading_fee
            daily_record.total_funding_fee = last_record.total_funding_fee
            daily_record.cumulative_turnover = last_record.cumulative_turnover
            daily_record.total_calc_profit_loss = last_record.total_calc_profit_loss

        session.add(daily_record)
        return daily_record

    except Exception:
        logger.exception("创建每日盈亏快照失败")
        return None


# ------------------------------
# API 相关
# ------------------------------
async def get_or_create_api_summary(
    session: AsyncSession,
    api_id: int,
    product_type: str,
    user_id: int,
) -> ApiProfitSummary:
    """获取或创建 API 汇总表（实时更新）"""
    # 增加 product_type 查询条件，锁限定 (api_id, product_type) 联合唯一行
    stmt = (
        select(ApiProfitSummary)
        .where(ApiProfitSummary.api_id == api_id)
        .where(ApiProfitSummary.product_type == product_type)
        .where(ApiProfitSummary.user_id == user_id)
        .with_for_update()  # 悲观行锁，锁住当前 api + 品种联合行
    )
    res = await session.execute(stmt)
    api_profit_summary = res.scalar_one_or_none()

    if not api_profit_summary:
        api_profit_summary = ApiProfitSummary(
            api_id=api_id,
            product_type=product_type,
            user_id=user_id,
        )
        api_profit_summary.init_value()
        session.add(api_profit_summary)
        await session.flush()

    return api_profit_summary


async def get_or_create_api_daily(
    session: AsyncSession,
    api_id: int,
    product_type: str,
    user_id: int,
) -> Optional[ApiProfitDaily]:
    """获取或创建 API 每日快照（日表）"""
    return await get_or_create_daily_snapshot(
        session=session,
        model_class=ApiProfitDaily,
        filters={"api_id": api_id, "product_type": product_type, "user_id": user_id},
        extra_fields={
            "profit_loss": DECIMAL_ZERO,
            "trading_fee": DECIMAL_ZERO,
            "funding_fee": DECIMAL_ZERO,
            "daily_turnover": DECIMAL_ZERO,
        },
    )


# ------------------------------
# 策略相关
# ------------------------------
async def get_or_create_strategy_summary(
    session: AsyncSession,
    strategy_id: str,
    initial_capital: Decimal,
    user_id: int,
) -> StrategyProfitSummary:
    """获取或创建策略汇总表（实时更新）"""
    stmt = (
        select(StrategyProfitSummary)
        .where(StrategyProfitSummary.strategy_id == strategy_id)
        .where(StrategyProfitSummary.user_id == user_id)
        .with_for_update()  # 悲观行锁，锁住这条策略行
    )
    res = await session.execute(stmt)
    strategy_profit_summary = res.scalar_one_or_none()
    if not strategy_profit_summary:
        strategy_profit_summary = StrategyProfitSummary(
            strategy_id=strategy_id,
            initial_capital=initial_capital,
            user_id=user_id,
        )
        strategy_profit_summary.init_value()
        session.add(strategy_profit_summary)
        await session.flush()

    return strategy_profit_summary


async def get_or_create_strategy_daily(
    session: AsyncSession,
    strategy_id: str,
    user_id: int,
    initial_capital: Decimal = DECIMAL_ZERO,
) -> Optional[StrategyProfitDaily]:
    return await get_or_create_daily_snapshot(
        session=session,
        model_class=StrategyProfitDaily,
        filters={"strategy_id": strategy_id, "user_id": user_id},
        extra_fields={
            "initial_capital": initial_capital,
            "current_asset": initial_capital,
            "peak_asset": initial_capital,
            "profit_loss": DECIMAL_ZERO,
            "trading_fee": DECIMAL_ZERO,
            "funding_fee": DECIMAL_ZERO,
            "daily_turnover": DECIMAL_ZERO,
            "drawdown_rate": DECIMAL_ZERO,
            "max_drawdown_rate": DECIMAL_ZERO,
        },
    )


def calculate_min_notional(
    maker_fee: float = 0.0002,   # 挂单手续费 0.02%
    taker_fee: float = 0.0004,   # 吃单手续费 0.04%
) -> Decimal:
    """
    计算【最小下单金额】
    确保每单盈利 ≥ 2次手续费（开仓+平仓）
    行业标准：避免策略亏手续费
    """
    total_fee_rate = Decimal(str(maker_fee)) + Decimal(str(taker_fee))
    min_notional = total_fee_rate * Decimal("100") * Decimal("2")  # 安全垫 2 倍

    # 最终最小金额：至少 5 USDT，防止太小
    return max(min_notional, Decimal("5"))