# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

from decimal import Decimal

from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.enums.grid_enums import GridConst, GridMode
from alpha_chain_x.models.enums.strategy_enums import StrategyLogType
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.services.strategy.exector.grid.base_grid import BaseGrid


class FuturesGridHooks:
    """
    合约网格钩子逻辑（无状态，组合注入 strategy）。

    实盘 FuturesGridStrategy 与回测 FuturesGridStrategyBacktest 共享同一份实现，
    调用方在 __init__ 里 self._logic = FuturesGridHooks(self)，方法体一行委托。

    依赖 strategy 提供的属性/方法（均由 BaseGrid 保证）：
      _current_grid_mode / _state / _order_mgr / _grid_rule
      factor_service / logger / initial_capital
      _was_strong_trend / _last_bad_pos_tp_check_ts
      _get_current_time / _save_strategy_log
      _on_h4_trend_trigger / _rebuild_grid
    """

    def __init__(self, strategy: "BaseGrid"):
        self.s = strategy

    # ---------- 挂单方向 ----------

    def can_place_order(self, side: PositionSide) -> bool:
        allow_map = {
            GridMode.HEDGE_ONLY: {PositionSide.LONG, PositionSide.SHORT},
            GridMode.SINGLE_LONG: {PositionSide.LONG},
            GridMode.SINGLE_SHORT: {PositionSide.SHORT},
        }
        return side in allow_map.get(self.s._current_grid_mode, set())

    # ---------- 数量 / 资金 ----------

    def cal_close_quantity(self, order: OrderUpdateData) -> Decimal:
        return order.executed_qty

    def calc_order_cap(self) -> Decimal:
        return (
            self.s.initial_capital
            * GridConst.GLOBAL_SAFE_RATIO
            * GridConst.ORDER_ALLOC_RATIO
        )

    # ---------- 每轮前置逻辑 ----------

    async def pre_grid_logic(self, indicators) -> bool:
        s = self.s
        if s._state.tp_adjust_tasks:
            s.logger.info(f"待调整止盈订单数量: {len(s._state.tp_adjust_tasks)}")
            await s._order_mgr.rebuild_tp_pending_orders()
            return True
        if s._order_mgr.is_bad_pos_scan_due():
            s._last_bad_pos_tp_check_ts = s._get_current_time()
            if await s._order_mgr.adjust_bad_positions_for_risk():
                s.logger.info("存在劣仓待调整，本轮优先处理仓位，跳过网格维护")
                return True
        return False

    # ---------- H4 趋势 ----------

    async def handle_h4_trend(
        self, indicators: SymbolIndicators, current_price: Decimal
    ) -> bool:
        s = self.s
        current_time = s._get_current_time()
        if not s._grid_rule.is_h4_trend_check_due(current_time):
            return False

        regime = s._grid_rule.judge_trend_regime(indicators)
        trigger, clear_side = s._grid_rule.calc_h4_trend_cancel(regime)
        if trigger:
            is_new_trend = not s._was_strong_trend
            s._was_strong_trend = True
            if is_new_trend:
                await s._save_strategy_log(
                    StrategyLogType.H4_TREND,
                    message=(
                        f"检测到 H4 强趋势，触发撤单保护 | "
                        f"撤单方向: {clear_side.value if clear_side else '双向'}"
                    ),
                    extra={
                        "clear_side": clear_side.value if clear_side else "BOTH",
                        "price": str(current_price),
                    },
                )
            await s._on_h4_trend_trigger(clear_side)
            return True

        if s._grid_rule.check_h4_trend_rebuild(s._was_strong_trend, regime):
            await s._rebuild_grid(current_price)
            s._was_strong_trend = False
            return True
        return False

    def is_trend_allow_open(self, side: PositionSide) -> bool:
        s = self.s
        adx_full = s.factor_service.get_adx_full(KlineInterval.H4)
        allow, msg = s._grid_rule.check_grid_open_allowed(side, adx_full)
        if not allow and msg:
            s.logger.warning(msg)
        return allow


class SpotGridHooks:
    """
    现货网格钩子逻辑（无状态，组合注入 strategy）。

    现货仅单向多头，无止盈调整 / 劣仓巡检 / H4 趋势管控：
      - pre_grid_logic / handle_h4_trend / is_trend_allow_open 不实现，
        调用方不委托，直接走 BaseGrid 默认实现（False / False / True）。
    """

    def __init__(self, strategy):
        self.s = strategy

    def can_place_order(self, side: PositionSide) -> bool:
        return (
            self.s._current_grid_mode == GridMode.SINGLE_LONG
            and side == PositionSide.LONG
        )

    def cal_close_quantity(self, order: OrderUpdateData) -> Decimal:
        return order.executed_qty - order.trade_fee

    def calc_order_cap(self) -> Decimal:
        return self.s.initial_capital * GridConst.GLOBAL_SAFE_RATIO