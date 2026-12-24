# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from typing import TYPE_CHECKING, Optional
from decimal import Decimal

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.strategy.order.order_processor import OrderStateStore
from alpha_chain_x.core.strategy.order.order_state_store import OrderProcessor
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyPositionGroupBase, StrategyPositionListResp
from alpha_chain_x.models.enums.order_enum import OrderStatus
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.repository.order.order_repo import OrderRepo
from alpha_chain_x.utils.order_utils import (
    get_order_side,
    is_strategy_internal_order
)
from alpha_chain_x.models.sql_models.strategy_trade import StrategyTrade
from alpha_chain_x.models.sql_models.strategy_order import StrategyOrder
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.utils.thread_safe import AtomicAsyncFlag
from alpha_chain_x.models.pydantic_models.internal.exchange.order import DbOrderUpdateData, OrderUpdateData

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy


class OrderManager:
    def __init__(self, strategy: "BaseTradingStrategy"):
        self.strategy: BaseTradingStrategy = strategy
        self.logger = strategy.logger

        self.store = OrderStateStore()
        self.processor = OrderProcessor(self.store, self.logger)
        self._executing_flag = AtomicAsyncFlag()

    async def initialize(self):
        await self._recover_strategy_state()
        self.set_order_executing(False)

    def is_order_executing(self) -> bool:
        return self._executing_flag.is_running()

    def set_order_executing(self, value: bool):
        self._executing_flag.set(value)

    # ==================== 对外查询接口（签名完全对齐旧版） ====================
    def get_active_order_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return self.store.get_active_ids(side)

    def get_canceled_order_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return self.store.get_canceled_ids(side)

    def get_pending_open_order_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return self.store.get_pending_ids(side, is_close=False)

    def get_pending_close_order_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return self.store.get_pending_ids(side, is_close=True)

    def get_pending_order_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return self.store.get_pending_ids(side, is_close=None)

    def has_active_orders(self) -> bool:
        return len(self.get_active_order_ids()) > 0

    def has_pending_orders(self) -> bool:
        return len(self.get_pending_order_ids()) > 0

    def has_pending_open_orders(self) -> bool:
        return len(self.get_pending_open_order_ids()) > 0

    def get_order(self, order_id: str) -> Optional[OrderUpdateData]:
        return self.store.get_order(order_id)

    def get_client_order_id(self, order_id: str) -> str:
        order = self.get_order(order_id)
        return order.client_order_id if order else ""

    def get_long_short_positions(self) -> tuple[Decimal, Decimal]:
        long_qty = DECIMAL_ZERO
        short_qty = DECIMAL_ZERO
        for od in self.store.iter_active_orders(PositionSide.LONG):
            long_qty += od.executed_qty
        for od in self.store.iter_active_orders(PositionSide.SHORT):
            short_qty += od.executed_qty
        return long_qty, short_qty

    def get_long_short_trade_counts(self) -> tuple[int, int]:
        long_trades = len(self.store.get_closed_close_ids(PositionSide.LONG))
        short_trades = len(self.store.get_closed_close_ids(PositionSide.SHORT))
        return long_trades, short_trades

    def calculate_position_avg_price(self, side: Optional[PositionSide] = None) -> Decimal:
        total_cost = DECIMAL_ZERO
        total_qty = DECIMAL_ZERO
        for od in self.store.iter_active_orders(side):
            qty = od.executed_qty
            total_qty += qty
            total_cost += qty * od.avg_fill_price
        return total_cost / total_qty if total_qty > 0 else DECIMAL_ZERO

    def get_active_open_position_quantity(self, side: Optional[PositionSide] = None) -> Decimal:
        total = DECIMAL_ZERO
        for od in self.store.iter_active_orders(side):
            total += od.executed_qty
        return total

    def calculate_long_short_unrealized_pnl(self, current_price: Decimal) -> tuple[Decimal, Decimal]:
        long_total_qty = DECIMAL_ZERO
        long_cost_total = DECIMAL_ZERO
        for od in self.store.iter_active_orders(PositionSide.LONG):
            qty = od.executed_qty
            long_total_qty += qty
            long_cost_total += od.avg_fill_price * qty

        short_total_qty = DECIMAL_ZERO
        short_cost_total = DECIMAL_ZERO
        for od in self.store.iter_active_orders(PositionSide.SHORT):
            qty = od.executed_qty
            short_total_qty += qty
            short_cost_total += od.avg_fill_price * qty

        long_unreal = long_total_qty * (current_price - (long_cost_total / long_total_qty)) if long_total_qty > 0 else DECIMAL_ZERO
        short_unreal = short_total_qty * ((short_cost_total / short_total_qty) - current_price) if short_total_qty > 0 else DECIMAL_ZERO
        return long_unreal, short_unreal

    def get_near_pending_open(self, side: PositionSide, target_price: Decimal, threshold: Decimal) -> Optional[OrderUpdateData]:
        for oid in self.get_pending_open_order_ids(side):
            od = self.get_order(oid)
            if not od:
                continue
            if abs(od.order_price - target_price) < threshold:
                return od
        return None

    def get_farthest_open_price(self, position_side: PositionSide, price: Decimal, step: Decimal) -> Decimal:
        if step <= DECIMAL_ZERO or price <= DECIMAL_ZERO:
            return DECIMAL_ZERO
        pending_orders = []
        for oid in self.get_pending_open_order_ids(position_side):
            od = self.get_order(oid)
            if od:
                pending_orders.append(od)
        if not pending_orders:
            return price - step if position_side == PositionSide.LONG else price + step
        if position_side == PositionSide.LONG:
            min_p = min(o.order_price for o in pending_orders)
            return min_p - step
        else:
            max_p = max(o.order_price for o in pending_orders)
            return max_p + step

    def log_all_order_status(self):
        self.logger.info("=== 全部订单注册表 ===")
        for order_id, order in self.store.registry.items():
            if order is None:
                continue
            if order.order_status == OrderStatus.CANCELED:
                continue
            self.logger.info(f"订单ID: {order_id}, 订单: {order}")
        self.log_all_positions()

    def log_all_positions(self):
        self.logger.info("=== 待成交开仓订单列表 ===")
        for oid in self.get_pending_open_order_ids():
            od = self.get_order(oid)
            if not od:
                continue
            side = get_order_side(od.position_side, od.is_close)
            self.logger.info(f"待成交:{od.order_id},  {od.client_order_id}, 挂单价格: {od.order_price}, 持仓方向: {od.position_side}, 交易方向: {side}")

        self.logger.info("=== 待成交平仓订单列表 ===")
        for oid in self.get_pending_close_order_ids():
            od = self.get_order(oid)
            if not od:
                continue
            side = get_order_side(od.position_side, od.is_close)
            self.logger.info(f"待成交: {od.order_id}, {od.client_order_id}, 挂单价格: {od.order_price}, 持仓方向: {od.position_side}, 交易方向: {side}")

        self.logger.info("=== 有效仓位 ===")
        for oid in self.get_active_order_ids():
            od = self.get_order(oid)
            if not od:
                continue
            side = get_order_side(od.position_side, od.is_close)
            self.logger.info(f"有效仓位: {od.order_id}, {od.client_order_id}, 挂单价格: {od.order_price}, 数量: {od.executed_qty}, 持仓方向: {od.position_side}, 交易方向: {side}")

    def get_strategy_position_group_base(self) -> StrategyPositionGroupBase:
        """获取分组汇总信息（不含position_list）"""
        return StrategyPositionGroupBase(
            total_count=len(self.store.registry),
            strategy_id=self.strategy.strategy_id,
            long_active_order_ids=self.store.get_active_ids_sorted(PositionSide.LONG),
            short_active_order_ids=self.store.get_active_ids_sorted(PositionSide.SHORT),
            pending_long_open_order_ids=self.store.get_pending_ids_sorted(PositionSide.LONG, False),
            pending_short_open_order_ids=self.store.get_pending_ids_sorted(PositionSide.SHORT, False),
            pending_long_close_order_ids=self.store.get_pending_ids_sorted(PositionSide.LONG, True),
            pending_short_close_order_ids=self.store.get_pending_ids_sorted(PositionSide.SHORT, True),
            long_close_open_order_ids=self.store.get_closed_open_ids_sorted(PositionSide.LONG),
            long_close_close_order_ids=self.store.get_closed_close_ids_sorted(PositionSide.LONG),
            short_close_open_order_ids=self.store.get_closed_open_ids_sorted(PositionSide.SHORT),
            short_close_close_order_ids=self.store.get_closed_close_ids_sorted(PositionSide.SHORT),
            canceled_long_open_order_ids=self.store.get_canceled_ids_sorted(PositionSide.LONG, False),
            canceled_short_open_order_ids=self.store.get_canceled_ids_sorted(PositionSide.SHORT, False),
            canceled_long_close_order_ids=self.store.get_canceled_ids_sorted(PositionSide.LONG, True),
            canceled_short_close_order_ids=self.store.get_canceled_ids_sorted(PositionSide.SHORT, True),
        )

    def get_strategy_position_overview(self) -> StrategyPositionListResp:
        """完整持仓概览：分组汇总 + position_list订单明细映射"""
        base = self.get_strategy_position_group_base()
        return StrategyPositionListResp(
            **base.model_dump(),
            position_list=self.store.registry
        )

    # ==================== 订单回调 & 持久化 ====================
    async def on_order_update(
        self,
        order_data: Optional[OrderUpdateData],
        position_side: Optional[PositionSide] = None
    ) -> bool:
        try:
            if not order_data:
                self.logger.warning(f"忽略无效订单: {order_data}")
                return False
            if not is_strategy_internal_order(order_data.client_order_id):
                self.logger.error(f"外部非法订单: {order_data}")
                await self._repair_strategy_positions()
                return False
            if self.strategy.symbol != order_data.symbol:
                return False
            if position_side is not None and order_data.position_side != position_side:
                return False

            existing_order = self.store.get_order(order_data.order_id)
            if existing_order:
                if existing_order.order_status == order_data.order_status and existing_order.executed_qty == order_data.executed_qty:
                    return False

            await self.processor.process(order_data)
            await self._persist_order(order_data)
            return True
        except Exception as e:
            self.logger.exception(f"order update error: {str(e)}")
            raise

    # ==================== DB恢复、持久化、撤单、异常修复（和原有逻辑对齐） ====================
    async def _recover_strategy_state(self):
        try:
            raw_orders = await OrderRepo.get_strategy_orders(
                self.strategy.strategy_id,
                self.strategy.user_id
            )
            if not raw_orders:
                self.logger.info("无恢复数据")
                return

            self.store.clear_all()
            latest_orders = OrderManager.deduplicate_raw_orders(raw_orders, self.logger)

            for od in latest_orders.values():
                await self.processor.process(od)

            self.logger.info(f"状态恢复完成，加载订单数量: {len(self.store.registry)}")
        except Exception as e:
            self.logger.exception(f"Failed to recover strategy state: {str(e)}")

    async def _save_order_and_trade_to_db(self, order_data: OrderUpdateData, session):
        try:
            user_id = self.strategy.user_id
            strategy_order = StrategyOrder.from_order_data(
                strategy_id=self.strategy.strategy_id,
                user_id=user_id,
                data=order_data
            )
            session.add(strategy_order)
            if order_data.order_status == OrderStatus.FILLED:
                trade = StrategyTrade.from_order_data(
                    strategy_id=self.strategy.strategy_id,
                    user_id=user_id,
                    data=order_data
                )
                session.add(trade)
        except Exception as e:
            self.logger.exception(f"{str(e)}")

    async def _persist_order(self, order_data: OrderUpdateData):
        calc_profit = self._calc_internal_realized_pnl(order_data)
        if self.strategy.product_type == ProductType.SPOT:
            order_data.realized_pnl = calc_profit   # 现货用自己算的

        async with get_async_session() as session:
            await self._save_order_and_trade_to_db(order_data, session)
            await self.strategy.profit_service.update_profit_change(order_data, calc_profit, session)

    async def _repair_strategy_positions(self):
        self.logger.error("⚠️ 策略检测到异常持仓，已自动暂停，请人工修复")
        await self.strategy.set_status(StrategyInstanceStatus.PAUSED)

    def _calc_internal_realized_pnl(self, close_order: OrderUpdateData) -> Decimal:
        if not close_order.is_close:
            return DECIMAL_ZERO

        open_order = self.processor.get_matched_open_order(close_order)
        if not open_order:
            self.logger.warning(f"无匹配的开仓订单: {close_order}")
            return DECIMAL_ZERO

        match_qty = close_order.executed_qty        # 这里用累计的成交量来计算，防止一笔订单多次成交计算出错
        if match_qty <= DECIMAL_ZERO:
            return DECIMAL_ZERO

        position_side = close_order.position_side
        real_pnl = DECIMAL_ZERO

        if position_side == PositionSide.LONG:
            # 多单平仓：平仓成交均价 - 开仓成交均价
            real_pnl = match_qty * (close_order.avg_fill_price - open_order.avg_fill_price)
        elif position_side == PositionSide.SHORT:
            # 空单平仓：开仓成交均价 - 平仓成交均价
            real_pnl = match_qty * (open_order.avg_fill_price - close_order.avg_fill_price)
        else:
            self.logger.warning(f"未知持仓方向，跳过盈亏计算: side={position_side}, order={close_order}")
            return DECIMAL_ZERO

        return real_pnl

    @staticmethod
    def deduplicate_raw_orders(raw_orders: list[DbOrderUpdateData], logger) -> dict[str, DbOrderUpdateData]:
        """
        公共去重逻辑：同order_id按状态优先级+主键ID取最新一条
        和 _recover_strategy_state 规则完全一致
        """
        latest_orders: dict[str, DbOrderUpdateData] = {}
        for order in raw_orders:
            if not order or not order.order_id:
                logger.warning(f"忽略无效订单: {order}")
                continue

            if not is_strategy_internal_order(order.client_order_id):
                logger.error(f"跳过外部策略订单: {order}")
                continue

            existing = latest_orders.get(order.order_id)
            if existing is None:
                latest_orders[order.order_id] = order
                continue

            new_prio = OrderStatus.priority(order.order_status)
            old_prio = OrderStatus.priority(existing.order_status)
            if new_prio > old_prio:
                latest_orders[order.order_id] = order
            elif new_prio == old_prio and order.id > existing.id:
                latest_orders[order.order_id] = order

        return latest_orders