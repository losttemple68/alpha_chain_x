# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from typing import Optional

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.consts import RiskLevel, StepType, StrategyEvent
from alpha_chain_x.models.enums.grid_enums import GridConst, GridFundRatio, GridMode, ShiftDir
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.pydantic_models.internal.strategy.snap_meta import AnyOrderSnapContent
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import (
    StrategyRunningParams,
)
from alpha_chain_x.models.pydantic_models.request.strategy.params_request import GridParams
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.enums.strategy_enums import ShiftSignal, StrategyLogType
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.services.strategy.exector.grid.grid_calculator import GridQuotaCalculator
from alpha_chain_x.services.strategy.exector.grid.grid_rule_service import GridRuleService
from alpha_chain_x.services.strategy.exector.grid.grid_state_store import (
    GridRuntimeState,
    GridStateStore,
)
from alpha_chain_x.services.strategy.exector.grid.gride_order_manager import GridOrderManager


class BaseGrid(BaseTradingStrategy):
    """
    网格策略基类。

    职责边界：
      - 生命周期（initialize/start/pause/close）
      - 主循环编排
      - 回调入口（on_order_update / _on_order_filled）
      - 网格重建 / H4 趋势 / 风控主流程
      - 钩子（子类实现差异：挂单策略、数量计算、模式判定）
      - 组装 StateStore / OrderManager / Rule / Quota

    具体能力全部委托：
      - 状态持久化 → GridStateStore
      - 订单动作/风控/劣仓 → GridOrderManager
      - 决策规则       → GridRuleService
      - 纯数值         → GridQuotaCalculator
    """

    def __init__(self, strategy_instance: StrategyRunningParams, api_info: UserApiKeyDTO):
        super().__init__(strategy_instance, api_info)

        # ========== 参数解析 ==========
        params_dict = (
            json.loads(self.params) if isinstance(self.params, str) else self.params
        )
        grid_params: GridParams = GridParams.model_validate(params_dict)
        self.logger.info(f"grid params: {grid_params}")

        self.grid_mode: GridMode = grid_params.grid_mode
        self.step_type: StepType = grid_params.step_type
        self.step_value: Decimal = grid_params.step_value
        self.stop_loss_ratio: Decimal = grid_params.stop_loss_ratio
        self._current_grid_mode: GridMode = self.grid_mode

        # ========== 运行时状态 ==========
        self._grid_refresh_task: Optional[asyncio.Task] = None
        self._step: Decimal = DECIMAL_ZERO
        self._is_rebuilding: bool = False
        self._was_strong_trend: bool = False
        self._last_bad_pos_tp_check_ts: int = 0
        self.loop_interval: int = int(GridConst.LOOP_INTERVAL)

        # ========== 持仓上限 ==========
        self._max_long_hold = self.max_hold_orders
        self._max_short_hold = self.max_hold_orders
        if self.grid_mode == GridMode.HEDGE_ONLY:
            self._max_long_hold = self.max_hold_orders // 2
            self._max_short_hold = self.max_hold_orders - self._max_long_hold

        # ========== 状态容器 & helper（具体实例化在 initialize） ==========
        self._state: GridRuntimeState = GridRuntimeState()
        self._store: Optional[GridStateStore] = None
        self._order_mgr: Optional[GridOrderManager] = None

        # ========== 纯逻辑服务（无副作用，可立即构造） ==========
        self._grid_calc: GridQuotaCalculator = GridQuotaCalculator(
            self.logger, self._logger_debug_dump
        )
        self._grid_rule: GridRuleService = GridRuleService(
            self.logger, self._logger_debug_dump, self.periodic_log
        )
        #====================================================
        self._loop_log_counter: int = 0

    async def initialize(self):
        await super().initialize()
        self._validate_strategy_params()

        # 1) 组装 Store + Manager
        self._store = GridStateStore(self.redis_client, self.strategy_id, self.logger)
        self._order_mgr = GridOrderManager(
            strategy=self,
            rule=self._grid_rule,
            quota=self._grid_calc,
            store=self._store,
            logger=self.logger,
        )

        # 2) 恢复运行状态
        await self.factor_service.fetch_all_indicators()

        self._state = await self._store.load()
        if self._state.tp_adjust_tasks:
            self._last_bad_pos_tp_check_ts = self._get_current_time()

        # 3) 计算初始步长 & 注册回调
        current_price = await self.get_current_market_price()
        self._step = await self._cal_step(current_price)
        self.on(event_name=StrategyEvent.ORDER_FILLED, callback=self._on_order_filled)

        self.logger.info(
            f"BaseGrid 初始化完成 | product_type={self.product_type} | step={self._step} "
            f"center={self._state.center_price} rebuild_ts={self._state.last_rebuild_ts}"
        )

        if self._state.center_price == DECIMAL_ZERO:
            await self._save_strategy_log(
                StrategyLogType.INIT,
                extra={
                    "center": str(self._state.center_price), 
                    "step": str(self._step),
                    "grid_mode": self.grid_mode.value
                },
            )

    async def start(self):
        await super().start()
        self.logger.info("🚀 网格策略启动 ---------------")
        if not self._grid_refresh_task or self._grid_refresh_task.done():
            self._grid_refresh_task = self.spawn(
                self._refresh_loop(),
                name=f"grid_refresh_{self.strategy_id}",
            )

    async def pause(self):
        await super().pause()
        self.logger.info("暂停网格策略")
        self._is_rebuilding = False

    async def _pre_stop(self) -> None:
        await super()._pre_stop()

    async def _close_self_resources(self) -> None:
        # 1) 清空持久化状态
        self.logger.info("清空网格状态------")
        try:
            if self._store:
                await self._store.clear()
        except Exception as e:
            self.logger.exception(f"[{self.strategy_id}] 清空网格状态异常: {e}")

        # 2) 释放引用
        self._grid_refresh_task = None
        self._order_mgr = None
        self._store = None
        if self._state:
            self._state.tp_adjust_tasks.clear()
            self._state.refill_tasks.clear()

        # 3) 父类清理
        await super()._close_self_resources()

    async def _refresh_loop(self):
        self.logger.info(
            f"🔄 网格循环启动 status={self.status} is_active={self.status.is_active}"
        )

        while self.status.is_active:
            try:
                await asyncio.sleep(self.loop_interval)
                if not self.status.is_active:
                    self._logger_debug_dump(
                        f"status={self.status} is_active={self.status.is_active}"
                    )
                    return
                self._loop_log_counter += 1
                if self._loop_log_counter == GridConst.LOOP_REPORT_INTERVAL + 1:
                    self._loop_log_counter = 0
                await self._run_grid_logic()
            except asyncio.CancelledError:
                self.logger.info("🔄 网格循环任务已取消")
                return
            except Exception as e:
                self.logger.error(f"网格循环异常: {e}")
                await asyncio.sleep(self.loop_interval)

    async def on_order_update(
        self,
        order_data: Optional[OrderUpdateData],
    ):
        had_pending_before = self.order_manager.has_pending_open_orders()

        position_side = self._resolve_position_side()

        await super().on_order_update(order_data, position_side)

        # 从有挂单 → 无挂单：触发重建完成标记
        if had_pending_before and not self.order_manager.has_pending_open_orders():
            self.logger.info(f"订单更新：{had_pending_before}, is_rebuilding={self._is_rebuilding}")
            if self._is_rebuilding:
                await self._execute_grid_rebuild()
                self.set_rebuild_status(False)

        self.order_manager.log_all_positions()

    async def _on_order_filled(self, order: OrderUpdateData):
        try:
            await self._order_mgr.handle_fill(order)
        except Exception as e:
            self.logger.exception(f"❌ 订单成交处理失败: {e}")

    async def _should_rebuild_grid(
        self, current_price: Decimal, indicators: SymbolIndicators
    ) -> bool:
        # ATR 模式：中线移位信号
        if self.step_type == StepType.ATR:
            shift_signal = await self.decide_mid_shift(
                current_price, self._state.center_price, indicators
            )
            return shift_signal == ShiftSignal.SHIFT

        # 固定步长模式：偏离档位阈值
        price_deviation = abs(current_price - self._state.center_price)
        distance_ratio = price_deviation / self._step
        self.logger.info(
            f"固定步长偏离校验 | center={self._state.center_price} "
            f"price={current_price} diff={price_deviation} "
            f"ratio={distance_ratio:.2f} threshold={GridConst.REBUILD_THRESHOLD}"
        )
        return distance_ratio >= GridConst.REBUILD_THRESHOLD

    async def _rebuild_grid(self, current_price: Decimal):
        self.logger.info(f"开始重构网格 =============center_price:{self._state.center_price}==================")
        if self._is_rebuilding:
            self.logger.warning("⚠️ 已有网格重建任务正在执行，本次跳过")
            return

        # 首建时用当前价作为中枢
        if self._state.center_price == DECIMAL_ZERO:
            self.logger.info(f"首次构建 | 获取当前价格作为中枢价格:{current_price}")
            await self._save_grid_center_price(current_price)

        indicators = self.factor_service.indicators
        new_center = self._grid_calc.calc_new_grid_center_price(
            indicators, self._state.center_price, current_price
        )
        old_center = self._state.center_price
        self._step = await self._cal_step(current_price)

        log_type = StrategyLogType.GRID_INIT if old_center == DECIMAL_ZERO else StrategyLogType.GRID_REBUILD
        await self._save_strategy_log(
            log_type,
            message=f"网格{'首次构建' if old_center == DECIMAL_ZERO else '中枢移位'} | "
                    f"中枢 {old_center} → {new_center}, step={self._step}",
            extra={
                "old_center": str(old_center), 
                "new_center": str(new_center),
                "step": str(self._step), 
                "price": str(current_price)
            },
        )
        self.logger.info(
            f"网格中枢移位重建 | old={old_center} new={new_center} step={self._step}"
        )
        await self._save_grid_center_price(new_center)

        self.set_rebuild_status(True)
        try:
            open_orders = self.order_manager.get_pending_open_order_ids()
            close_orders = self.order_manager.get_pending_close_order_ids()

            if open_orders or close_orders:
                self.logger.info(
                    f"检测到未了结挂单：开仓={len(open_orders)} 平仓={len(close_orders)}，"
                    f"执行全撤单+风险仓位修正"
                )
                if open_orders:
                    await self.cancel_all_open_pending_orders()

                self.order_manager.log_all_positions()

                self.logger.info("挂单清理完成，执行网格重建逻辑")
                if not self.order_manager.get_pending_open_order_ids():
                    await self._execute_grid_rebuild()
                    self.set_rebuild_status(False)
            else:
                await self._execute_grid_rebuild()
                self.set_rebuild_status(False)

        except Exception as e:
            self.logger.exception(f"❌ 网格重建流程异常，策略将停止保护仓位: {e}")
            await self._save_strategy_log(
                StrategyLogType.GRID_REBUILD_FAILED,
                message=str(e)
            )
            await self.stop()

    async def _execute_grid_rebuild(self):
        self.logger.info("🔥 重构网格开始---------")
        await self._rebuild_grid_strategy()
        await self._save_last_rebuild_ts()

    async def _rebuild_grid_strategy(self):
        center_price = self._state.center_price
        if center_price <= DECIMAL_ZERO:
            self.logger.warning(f"⚠️ 中枢价异常，跳过重建网格: {center_price}")
            return

        await self._place_grid_orders()

    async def _check_risk(self) -> bool:
        try:
            level = self._order_mgr.get_risk_level()
            if level >= RiskLevel.DANGER:
                self.logger.warning(f"[风控] 账户风险过高 {level}")
                await self._save_strategy_log(
                    StrategyLogType.RISK_TRIGGER,
                    message="账户风险达到 DANGER 级别，策略自动停止",
                    extra={"risk_level": level.value},
                )
                await self.stop()
                return False
            return True
        except Exception as e:
            self.logger.error(f"风控检查异常: {e}")
            return False

    def _get_risk_level(self) -> RiskLevel:
        return self._order_mgr.get_risk_level()

    def _is_allow_rebuild(self, curr_shift_dir: ShiftDir) -> bool:
        now_ts = self._get_current_time()
        allow = self._grid_rule.is_allow_rebuild(
            curr_shift_dir=curr_shift_dir,
            last_rebuild_ts=self._state.last_rebuild_ts,
            now_ts=now_ts,
            is_rebuilding=self._is_rebuilding,
        )
        self._logger_debug_dump(
            f"允许重建={allow} dir={curr_shift_dir} "
            f"last_ts={self._state.last_rebuild_ts} now={now_ts} "
            f"busy={self._is_rebuilding}"
        )
        return allow

    async def decide_mid_shift(
        self, current_price: Decimal, center_price: Decimal, indicators: SymbolIndicators
    ) -> ShiftSignal:
        return self._grid_rule.decide_mid_shift(current_price, center_price, indicators)

    def set_rebuild_status(self, busy: bool) -> bool:
        old = self._is_rebuilding
        if old == busy:
            self.logger.debug(f"网格重建状态无需变更，当前busy={old}")
            self.logger.print_full_stack()
            return False
        self._is_rebuilding = busy
        self.logger.info(
            "🔒 网格重建标记置为【执行中】" if busy else "✅ 网格重建标记置为【空闲】，锁释放"
        )
        return True

    async def _save_grid_center_price(self, price: Decimal) -> None:
        self._state.center_price = price
        if self._store:
            await self._store.save_center_price(price)

    async def _save_last_rebuild_ts(self) -> None:
        self._state.last_rebuild_ts = self._get_current_time()
        if self._store:
            await self._store.save_last_rebuild_ts(self._state.last_rebuild_ts)

    async def _save_tp_adjust_tasks(self) -> None:
        if self._store:
            await self._store.save_tp_adjust_tasks(self._state.tp_adjust_tasks)

    async def _save_refill_repost_tasks(self) -> None:
        if self._store:
            await self._store.save_refill_tasks(self._state.refill_tasks)

    def _get_single_max_hold(self, position_side: PositionSide) -> int:
        """默认实现：合约在 HEDGE_ONLY 模式下带偏移，现货/单边直接返回上限"""
        if position_side == PositionSide.LONG:
            hold = self._max_long_hold
        elif position_side == PositionSide.SHORT:
            hold = self._max_short_hold
        else:
            self.logger.error(f"未知持仓方向: {position_side}")
            return 0
        if self._current_grid_mode == GridMode.HEDGE_ONLY:
            hold += GridConst.SINGLE_MAX_HOLD_OFFSET
        return hold

    async def _build_order_snap_content(self) -> AnyOrderSnapContent:
        return await self._order_mgr.build_snap_content()

    async def get_strategy_debug_snapshot(self) -> dict:
        snapshot = await super().get_strategy_debug_snapshot()
        snapshot.update(
            {
                "grid_mode": self.grid_mode.value,
                "_current_grid_mode": self._current_grid_mode.value,
                "step_type": self.step_type.value,
                "step_value": str(self.step_value),
                "stop_loss_ratio": str(self.stop_loss_ratio),
                "max_hold_orders": self.max_hold_orders,
                "max_long_hold": self._max_long_hold,
                "max_short_hold": self._max_short_hold,
                "grid_center_price": str(self._state.center_price),
                "step": str(self._step),
                "risk_level": self._order_mgr.get_risk_level().value
                if self._order_mgr
                else RiskLevel.SAFE.value,
                "pending_refill_list": [
                    item.model_dump() for item in self._state.refill_tasks
                ],
                "pending_adjust_orders": [
                    item.model_dump() for item in self._state.tp_adjust_tasks
                ],
            }
        )
        return snapshot

    def _validate_strategy_params(self):
        """策略参数合法性校验（同步方法）"""
        if self.stop_loss_ratio < DECIMAL_ZERO:
            raise ValueError("止损比例不能为负数")

        if self.max_hold_orders <= 0:
            raise ValueError("网格档位必须大于 0")

        if self.grid_mode not in GridMode:
            raise ValueError(f"不支持的网格模式: {self.grid_mode}")

        if self.step_type not in StepType:
            raise ValueError(f"不支持的步长类型: {self.step_type}")

    async def _place_grid_orders(self):
        """根据网格模式下单"""
        try:
            await self._execute_safely(self._place_side_grid_orders)
        except Exception as e:
            self.logger.exception(f"❌ 网格挂单执行失败: {str(e)}")

    async def _place_side_grid_orders(self):
        """双向对冲网格总入口：同时重建多空两侧网格+刷新止盈"""
        try:
            self.logger.info(f"_place_hedge_grid_orders-开始执行, self._current_grid_mode:{self._current_grid_mode}")
            if self._can_place_order(PositionSide.LONG) and self._order_mgr.can_open_new_grid_order(PositionSide.LONG):
                await self._order_mgr.place_single_side_grid(PositionSide.LONG)

            if self._can_place_order(PositionSide.SHORT) and self._order_mgr.can_open_new_grid_order(PositionSide.SHORT):
                await self._order_mgr.place_single_side_grid(PositionSide.SHORT)
        except Exception as e:
            self.logger.exception(f"❌ 网格重建整体失败: {str(e)}")

    def _calc_quantity(self, side: PositionSide, min_order_notional: Decimal) -> Decimal:
        single_max_open: int = self.max_hold_orders
        pool_ratio: Decimal = Decimal("1")
        if self.position_side == PositionSide.BOTH:
            if self._current_grid_mode == GridMode.HEDGE_ONLY:
                single_max_open = self.max_hold_orders // 2
                if side == PositionSide.LONG:
                    pool_ratio = GridFundRatio.BALANCE_LONG
                elif side == PositionSide.SHORT:
                    pool_ratio = GridFundRatio.BALANCE_SHORT
            else:
                single_max_open = self.max_hold_orders

        per_qty = self._grid_calc.calc_single_quantity(
            order_capital=self._calc_order_cap(),
            single_max_open=single_max_open,
            grid_center_price=self._state.center_price,
            leverage=self.leverage,
            min_order_notional=min_order_notional,
            pool_ratio=pool_ratio,
        )
        return per_qty

    def _resolve_position_side(self):
        if self.grid_mode == GridMode.SINGLE_LONG:
            position_side = PositionSide.LONG
        elif self.grid_mode == GridMode.SINGLE_SHORT:
            position_side = PositionSide.SHORT
        elif self.grid_mode == GridMode.HEDGE_ONLY:
            position_side = None  # 不指定position_side

        return position_side

    async def _run_grid_logic(self):
        try:
            # 0. 指标
            if not await self.factor_service.fetch_all_indicators():
                self.logger.warning("⚠️ 获取指标失败，跳过本次执行")
                return
            indicators = self.factor_service.indicators

            # 1. 前置钩子（Futures: 止盈调整+劣仓巡检；Spot: 空实现）
            if await self._pre_grid_logic(indicators):
                return

            # 2. 风控
            if not await self._check_risk():
                self.logger.warning("❌ 风控检查未通过，跳过本次执行")
                return

            # 3. 当前价
            current_price = await self.get_current_market_price()
            if current_price <= DECIMAL_ZERO:
                self.logger.warning("⚠️ 获取市场价格失败，跳过本次执行")
                return

            if self._step <= DECIMAL_ZERO:
                self.logger.info("step 未初始化（初始化时行情缺失），本轮重新计算")
                self._step = await self._cal_step(current_price)

            center_price = self._state.center_price

            # 4. 首建
            if center_price == DECIMAL_ZERO:
                self.logger.info(f"初次运行，初始化中枢价: {current_price}, step={self._step}")
                await self._rebuild_grid(current_price)
                return

            # 5. H4 趋势管控（差异用 _on_h4_trend_trigger 钩子）
            if await self._handle_h4_trend(indicators, current_price):
                return

            # 6. 重建判定
            curr_shift_dir = self._grid_rule.calc_shift_direction(
                current_price, center_price, indicators
            )
            if not self._is_allow_rebuild(curr_shift_dir):
                self._logger_debug_dump(
                    f"⚠️ 跳过网格重建：方向校验不通过 | "
                    f"price={current_price} center={center_price} shift_dir={curr_shift_dir}"
                )
                return

            if await self._should_rebuild_grid(current_price, indicators):
                await self._rebuild_grid(current_price)

        except Exception as e:
            self.logger.error(f"网格策略执行异常: {e}", exc_info=True)

    async def _on_h4_trend_trigger(self, clear_side: Optional[PositionSide]) -> None:
        """H4 强趋势触发时的清仓动作。默认：clear_side 为 None 则双向全撤。"""
        if clear_side is not None:
            await self._order_mgr.cancel_all_open_pending_orders(clear_side)
        else:
            await self._order_mgr.cancel_all_open_pending_orders(PositionSide.LONG)
            await self._order_mgr.cancel_all_open_pending_orders(PositionSide.SHORT)

    async def _cal_step(self, current_price: Decimal) -> Decimal:
        if self.step_type == StepType.ATR:
            step = self.factor_service.get_grid_spacing()
            self.logger.debug(f"DEBUG_ATR_STEP calc: price={current_price}, step=f{step}")
            return step
        elif self.step_type == StepType.FIXED:
            return self.step_value
        elif self.step_type == StepType.PERCENT:
            return current_price * self.step_value / Decimal("100")
        else:
            raise ValueError(f"未知 StepType: {self.step_type!r}")

    def is_allow_loss(self) -> bool:
        # 强趋势允许亏损离场
        # 后续可补逻辑，如果一个仓位调整3次了，则允许亏损
        return self._was_strong_trend

    def periodic_log(self, msg: str):
        if self._loop_log_counter == GridConst.LOOP_REPORT_INTERVAL:
            self.logger.info(msg)

    # ---------- 差异钩子（默认实现） ----------
    async def _pre_grid_logic(self, indicators) -> bool:
        """返回 True 表示本轮已处理、跳过后续网格维护。默认不处理。"""
        return False

    def _can_place_order(self, side: PositionSide) -> bool:
        """当前模式下是否允许在该方向挂单。"""
        raise NotImplementedError

    def _cal_close_quantity(self, order: OrderUpdateData) -> Decimal:
        ... 

    def _calc_order_cap(self) -> Decimal:
        ...

    async def _handle_h4_trend(self, indicators: SymbolIndicators, current_price: Decimal) -> bool:
        """H4 趋势管控钩子"""
        return False

    def is_trend_allow_open(self, side: PositionSide) -> bool:
        return True