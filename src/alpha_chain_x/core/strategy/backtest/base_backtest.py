# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from abc import abstractmethod
from decimal import Decimal
from typing import Optional

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.strategy.backtest.mock_factor_service import MockFactorService
from alpha_chain_x.core.strategy.backtest.mock_market_service import MockMarketService
from alpha_chain_x.core.strategy.backtest.mock_monitor import MockRiskMonitor
from alpha_chain_x.core.strategy.backtest.mock_profit_service import MockProfitService
from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy
from alpha_chain_x.models.enums.backtest_enum import get_backtest_fee_rate
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.exchange_enum import PositionSide, QuoteCoin
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestParams, EquityCurve, EquitySnapshot
from alpha_chain_x.models.enums.order_enum import OrderType, OrderStatus, OrderSide
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.core.strategy.backtest.mock_order_manager import MockOrderManager
from alpha_chain_x.repository.backtest.record_repo import BackTestRecordRepo
from alpha_chain_x.utils.order_utils import generate_client_order_id
from alpha_chain_x.config.settings import settings

RECORD_FALLBACK_INTERVAL_MS: int = 3_600_000

class BaseBacktestStrategy(BaseTradingStrategy):
    def __init__(self, strategy_instance: BacktestParams, api_info: UserApiKeyDTO):
        self.task_id = strategy_instance.task_id  # 回测策略实例ID，提前赋值，_init_logger 中使用

        super().__init__(strategy_instance, api_info)

        # 回测数据
        self.logger.debug(f"回测任务开始：{strategy_instance.task_id}, id:{strategy_instance.task_id}")
        self.current_price: Decimal = DECIMAL_ZERO
        self.current_timestamp: int = 0

        self.profit_service: MockProfitService = MockProfitService(self)
        self.order_manager: MockOrderManager = MockOrderManager(self.task_id, self)
        self.market_service: MockMarketService = MockMarketService(self)
        self.risk_monitor: MockRiskMonitor = MockRiskMonitor(self)
        self.factor_service: MockFactorService = MockFactorService(self)

        self._last_recorded_total_pnl: Optional[Decimal] = None
        self._last_recorded_ts: Optional[int] = None
        self.equity_curve: EquityCurve = EquityCurve(
            initial_capital=self.initial_capital,
            snapshots=[],
        )

    def _init_logger(self):
        self.logger = UvicLogger(
            name=f"backtest_exec_{self.task_id}",
            level=settings.LOG_LEVEL,
            log_file=f"logs/backtest_log/{self.task_id}.log",
        )

    @abstractmethod
    async def on_bar(self):
        pass

    async def _init_real_time_trade(self):
        self.logger.debug("回测初始化中...")

    async def start(self):
        await super().initialize()
        self.logger.info("[回测] 网格策略已启动")

    async def stop(self):
        self.logger.info("[回测] 网格策略已停止")

    async def _init_subscription(self):
        pass

    async def _place_order_common(
        self,
        side: OrderSide,
        quantity: Decimal,
        order_type: OrderType,
        position_side: PositionSide,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None,
        **kwargs,
    ) -> str | None:
        self.logger.debug(
            f"回测下单参数: client_order_id:{client_order_id} symbol={self.symbol}, position_side={position_side}, "
            f"side={side}, quantity={quantity}, order_type={order_type}, price={price}"
        )
        try:
            if quantity <= DECIMAL_ZERO:
                self.logger.warning(f"[回测] 下单数量异常，无法下单:{quantity}")
                return None

            order_price = price if order_type == OrderType.LIMIT else self.current_price
            if order_price is None or order_price <= DECIMAL_ZERO:
                self.logger.warning(f"[回测] 价格异常，无法下单:{order_price}")
                return None

            order_status = OrderStatus.NEW
            client_order_id = client_order_id or generate_client_order_id(
                exchange=self.exchange,
                symbol=self.symbol,
            )
            order_id = await self.order_manager.create_backtest_order(
                symbol=self.symbol,
                side=side,
                position_side=position_side,
                quantity=quantity,
                price=order_price,
                order_type=order_type,
                client_order_id=client_order_id,
                order_status=order_status,
            )

            return order_id
        except Exception as e:
            self.logger.print_full_stack()
            self.logger.exception(f"下单失败: {e}")
            return None

    async def cancel_all_pending_orders(self):
        await super().cancel_all_pending_orders()

    async def match_pending_orders(self):
        """订单撮合"""
        for order_id in self.order_manager.get_pending_order_ids():
            order = self.order_manager.get_order(order_id)
            if not order or order.order_status != OrderStatus.NEW:
                continue

            if self._is_order_match(order):
                msg = "[平仓单成交]" if order.is_close else "[开仓单成交]"
                self.logger.debug(
                    f"{msg}, order_id:{order_id}, client_order_id:{order.client_order_id}, "
                    f"is_close:{order.is_close}, current_price:{self.current_price}, order_price:{order.order_price}"
                )
                await self._fill_order(order, is_close=order.is_close)


    def _is_order_match(self, order: OrderUpdateData):
        # is_exit_order: True=匹配平仓挂单，False=匹配开仓挂单
        pass

    async def _fill_order(self, order: OrderUpdateData, is_close: bool):
        # 1. 复制订单并更新成交信息
        filled_order = order.model_copy(deep=True)
        # order_id 保持不变

        filled_order.avg_fill_price = self.current_price  # 成交价格 = 当前回测价格
        filled_order.order_status = OrderStatus.FILLED
        filled_order.executed_qty = order.order_qty
        filled_order.trade_time = self.current_timestamp

        # 手续费
        fee_rate = get_backtest_fee_rate(self.product_type)
        filled_order.trade_fee = filled_order.executed_qty * filled_order.avg_fill_price * fee_rate
        filled_order.fee_currency = QuoteCoin.USDT

        if is_close:
            self.logger.debug(
                f"executed_qty:{filled_order.executed_qty}, "
                f"avg_fill_price:{filled_order.avg_fill_price}, fee_rate:{fee_rate}, trade_fee:{filled_order.trade_fee}"
            )
        # 盈亏计算放在 mock_order_manager，减少一次订单列表遍历
        # filled_order.realized_pnl

        await self.on_order_update(filled_order)
        self.order_manager.log_all_positions()

    async def cancel_order(self, order_id: str):
        self.logger.info(f"cancel_order: {order_id}")
        order_data = self.order_manager.get_order(order_id)
        if not order_data:
            self.logger.error(f"未找到订单: {order_id}")
            return False

        cancel_order_data = order_data.model_copy(deep=True)
        cancel_order_data.order_status = OrderStatus.CANCELED
        await self.on_order_update(cancel_order_data)

    async def cancel_all_open_pending_orders(self, side: Optional[PositionSide] = None) -> list[str]:
        # self.logger.info(f"cancel_all_open_pending_orders: {side}")
        open_orders_snapshot = self.order_manager.get_pending_open_order_ids(side)
        for order_id in open_orders_snapshot:
            await self.cancel_order(order_id)

        return []

    async def cancel_all_close_pending_orders(self, side: Optional[PositionSide] = None) -> list[str]:
        self.logger.info(f"cancel_all_close_pending_orders: {side}")
        close_orders_snapshot = self.order_manager.get_pending_close_order_ids(side)
        for order_id in close_orders_snapshot:
            await self.cancel_order(order_id)

        return []

    async def record_equity_snapshot(self):
        long_unrealized_pnl, short_unrealized_pnl = self.order_manager.calculate_long_short_unrealized_pnl(
            self.current_price
        )
        # self.logger.debug(
        #     f"[回测] 记录净值: {self.current_price}, "
        #     f"long_unrealized_pnl: {long_unrealized_pnl}, "
        #     f"short_unrealized_pnl: {short_unrealized_pnl}"
        # )
        long_position, short_position = self.order_manager.get_long_short_positions()
        long_trade_count, short_trade_count = self.order_manager.get_long_short_trade_counts()
        long_profit, short_profit = self.profit_service.get_long_short_profit()

        snapshot = EquitySnapshot(
            timestamp=self.current_timestamp,
            price=self.current_price,
            long_position=long_position,
            short_position=short_position,
            long_trade_count=long_trade_count,
            short_trade_count=short_trade_count,
            long_realized_pnl=long_profit.total_profit_loss,
            short_realized_pnl=short_profit.total_profit_loss,
            long_unrealized_pnl=long_unrealized_pnl,
            short_unrealized_pnl=short_unrealized_pnl,
            total_fee=long_profit.total_trading_fee + short_profit.total_trading_fee,
            total_funding_fee=long_profit.total_funding_fee + short_profit.total_funding_fee,
        )

        current_trigger_pnl = snapshot.total_realized_pnl

        value_changed = (
            self._last_recorded_total_pnl is None
            or current_trigger_pnl != self._last_recorded_total_pnl
        )
        time_elapsed = (
            self._last_recorded_ts is None
            or self.current_timestamp - self._last_recorded_ts >= RECORD_FALLBACK_INTERVAL_MS
        )

        if value_changed or time_elapsed:
            self.equity_curve.snapshots.append(snapshot)
            self._last_recorded_total_pnl = current_trigger_pnl
            self._last_recorded_ts = self.current_timestamp

    async def save_equity_curve_to_db(self):
        self.logger.debug("保存回测净值曲线=========")
        await BackTestRecordRepo.save_equity_curve(
            self.task_id, 
            self.user_id, 
            self.equity_curve,
        )

    async def get_current_market_price(self):
        # 计算持仓风险
        try:
            self.risk_monitor.build_current_positions_from_orders(self.current_price, self.current_timestamp)
            return self.current_price
        except Exception as e:
            self.logger.exception(f"获取行情异常: {str(e)}")

    async def _save_status_to_db(self, status: StrategyInstanceStatus):
        # 回测不用存到数据库里
        pass
