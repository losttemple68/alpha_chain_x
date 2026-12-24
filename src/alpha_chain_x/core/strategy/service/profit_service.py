# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.pydantic_models.response.profit_resp import (
    ApiProfitDailyResp,
    ApiProfitSummaryResp,
    StrategyProfitDailySchema,
    StrategyProfitSummaryResp,
)
from alpha_chain_x.models.sql_models.api_profit_daily import ApiProfitDaily
from alpha_chain_x.models.sql_models.api_profit_summary import ApiProfitSummary
from alpha_chain_x.models.sql_models.strategy_profit_daily import StrategyProfitDaily
from alpha_chain_x.models.sql_models.strategy_profit_summary import StrategyProfitSummary
from alpha_chain_x.utils.order_utils import calc_fee_in_usdt

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy

from alpha_chain_x.models.pydantic_models.internal.exchange.order import FundingFee, OrderUpdateData
from alpha_chain_x.utils.profit_utils import (
    get_or_create_api_daily,
    get_or_create_strategy_daily,
    get_or_create_strategy_summary,
    get_or_create_api_summary,
)


class ProfitService:
    def __init__(self, strategy: BaseTradingStrategy):
        self.strategy = strategy
        self.logger = strategy.logger
        self.strategy_profit: Optional[StrategyProfitSummaryResp] = None
        self.strategy_daily: Optional[StrategyProfitDailySchema] = None
        self.api_profit: Optional[ApiProfitSummaryResp] = None
        self.api_daily: Optional[ApiProfitDailyResp] = None

    async def _load_profit_objects(self, session):
        """一次性查询四类盈亏对象，任一失败返回 None。"""
        api_summary: ApiProfitSummary = await get_or_create_api_summary(
            session,
            self.strategy.api_id,
            self.strategy.product_type,
            self.strategy.user_id,
        )
        api_daily: ApiProfitDaily = await get_or_create_api_daily(
            session,
            self.strategy.api_id,
            self.strategy.product_type,
            self.strategy.user_id,
        )
        strategy_summary: StrategyProfitSummary = await get_or_create_strategy_summary(
            session,
            self.strategy.strategy_id,
            self.strategy.initial_capital,
            self.strategy.user_id,
        )
        strategy_daily: StrategyProfitDaily = await get_or_create_strategy_daily(
            session,
            self.strategy.strategy_id,
            self.strategy.user_id,
        )

        if not (api_summary and api_daily and strategy_summary and strategy_daily):
            self.logger.warning("盈亏对象查询失败，跳过更新")
            return None

        return api_summary, api_daily, strategy_summary, strategy_daily

    async def initialize(self):
        async with get_async_session() as session:
            result = await self._load_profit_objects(session)
            if result is None:
                return

            api_summary, api_daily, strategy_summary, strategy_daily = result

            self.api_profit = ApiProfitSummaryResp.model_validate(api_summary)
            self.strategy_profit = StrategyProfitSummaryResp.model_validate(strategy_summary)
            self.strategy_daily = StrategyProfitDailySchema.model_validate(strategy_daily)
            self.api_daily = ApiProfitDailyResp.model_validate(api_daily)

            self.logger.info("profit-service --- init complete, profit summary loaded to memory ---")

    async def update_profit_change(self, order_data: OrderUpdateData, calc_profit: Decimal, session):
        # 更新策略盈亏
        if not order_data:
            self.logger.warning(f"订单不存在: {order_data}")
            return

        if order_data.executed_qty == DECIMAL_ZERO:
            self.logger.debug("订单无成交，跳过盈亏更新")
            return

        result = await self._load_profit_objects(session)
        if result is None:
            return

        api_summary, api_daily, strategy_summary, strategy_daily = result

        profit = order_data.realized_pnl
   
        turnover = order_data.executed_qty * order_data.avg_fill_price
        trade_fee = calc_fee_in_usdt(order_data)

        self.logger.debug(
            f"[更新盈亏]: profit={profit:.4f}, calc_profit={calc_profit:.4f} trade_fee={trade_fee:.4f}, turnover={turnover:.4f}"
        )
        # 更新内存字段
        api_summary.update_profit_stat(profit, calc_profit, trade_fee, turnover)
        api_daily.update_profit_stat(profit, calc_profit, trade_fee, turnover)

        strategy_summary.update_profit_stat(profit, calc_profit, trade_fee, turnover)
        strategy_daily.update_profit_stat(profit, calc_profit, trade_fee, turnover)
        strategy_summary.calculate_asset_and_drawdown()

        await session.flush()

        self.api_profit = ApiProfitSummaryResp.model_validate(api_summary)
        self.strategy_profit = StrategyProfitSummaryResp.model_validate(strategy_summary)

    async def update_funding_fee(self, funding_data: FundingFee):
        async with get_async_session() as session:
            result = await self._load_profit_objects(session)
            if result is None:
                return

            api_summary, api_daily, strategy_summary, strategy_daily = result

            total_amount = funding_data.first_income + funding_data.second_income
            api_summary.update_funding_fee(total_amount)
            api_daily.update_funding_fee(total_amount)
            strategy_summary.update_funding_fee(total_amount)
            strategy_daily.update_funding_fee(total_amount)

    async def get_profit_summary(self) -> Optional[StrategyProfitSummaryResp]:
        return self.strategy_profit

    async def get_api_profit_summary(self) -> Optional[ApiProfitSummaryResp]:
        return self.api_profit

    async def get_strategy_daily(self) -> Optional[StrategyProfitDailySchema]:
        return self.strategy_daily

    async def get_api_daily(self) -> Optional[ApiProfitDailyResp]:
        return self.api_daily
