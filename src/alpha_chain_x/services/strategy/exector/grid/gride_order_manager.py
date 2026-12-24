# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.consts import RiskLevel
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType
from alpha_chain_x.models.enums.grid_enums import (
    GridConst,
    OrderSnapRemark,
)
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.models.enums.order_enum import (
    OrderOperateType,
    OrderSide,
    OrderStatus,
    OrderType,
)
from alpha_chain_x.models.enums.strategy_enums import StrategyLogType
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.pydantic_models.internal.strategy.grid_models import (
    RefillRepostTask,
    TpAdjustTask,
)
from alpha_chain_x.models.pydantic_models.internal.strategy.snap_meta.grid_snap_meta import (
    GridSnapMeta,
)
from alpha_chain_x.services.strategy.exector.grid.grid_calculator import GridQuotaCalculator
from alpha_chain_x.services.strategy.exector.grid.grid_rule_service import GridRuleService
from alpha_chain_x.services.strategy.exector.grid.grid_state_store import (
    GridStateStore,
)
from alpha_chain_x.utils.order_utils import (
    generate_client_order_id,
    get_order_side,
    is_canceled_order,
    is_filled_order,
    refresh_close_client_order_id,
)

if TYPE_CHECKING:
    from alpha_chain_x.services.strategy.exector.grid.base_grid import BaseGrid


class GridOrderManager:
    def __init__(
        self,
        strategy: "BaseGrid",
        rule: GridRuleService,
        quota: GridQuotaCalculator,
        store: GridStateStore,
        logger: UvicLogger,
    ):
        self._s = strategy
        self._rule = rule
        self._quota = quota
        self._store = store
        self._logger = logger

    def calc_next_open_step(self, order: OrderUpdateData) -> Decimal:
        step = self._s._step
        if step < DECIMAL_ZERO:
            self._logger.error(
                f"网格步进不能小于0 | step={step} side={order.position_side.name} "
                f"ref_price={order.order_price} tag=refill_open"
            )
            return step

        long_cnt = len(self._s.order_manager.get_active_order_ids(PositionSide.LONG))
        short_cnt = len(self._s.order_manager.get_active_order_ids(PositionSide.SHORT))

        self._logger.debug(
            f"refill_open start | side={order.position_side.name} ref_price={order.order_price} "
            f"long_cnt={long_cnt} short_cnt={short_cnt} base_step={step}"
        )

        if order.position_side == PositionSide.LONG and long_cnt < short_cnt:
            return step
        if order.position_side == PositionSide.SHORT and short_cnt < long_cnt:
            return step

        return self._rule.cal_next_step(step, long_cnt, short_cnt)

    def calc_next_open_price(self, order: OrderUpdateData, next_step: Decimal) -> Decimal:
        if order.position_side == PositionSide.LONG:
            return order.order_price - next_step
        if order.position_side == PositionSide.SHORT:
            return order.order_price + next_step
        raise ValueError(f"未知持仓方向: {order.position_side}")

    def _calc_next_step(self, order: OrderUpdateData) -> Decimal:
        """计算 close 偏移量（带方向，多正空负），合约/现货共用"""
        step = self._s._step
        if step < DECIMAL_ZERO:
            self._logger.error(
                f"网格步进不能小于0 | step={step} side={order.position_side.name} "
                f"ref_price={order.order_price} tag=refill_close"
            )
            return DECIMAL_ZERO

        long_cnt = len(self._s.order_manager.get_active_order_ids(PositionSide.LONG))
        short_cnt = len(self._s.order_manager.get_active_order_ids(PositionSide.SHORT))

        self._logger.debug(
            f"refill_close step calc | side={order.position_side.name} ref_price={order.order_price} "
            f"long_cnt={long_cnt} short_cnt={short_cnt} base_step={step}"
        )

        if order.position_side == PositionSide.LONG and long_cnt > short_cnt:
            return step
        if order.position_side == PositionSide.SHORT and long_cnt < short_cnt:
            return -step

        next_step = self._rule.cal_next_step(step, long_cnt, short_cnt)
        if order.position_side == PositionSide.LONG:
            return next_step
        return -next_step

    def calc_next_close_price(self, order: OrderUpdateData) -> Decimal:
        next_step = self._calc_next_step(order)
        if self._s.product_type == ProductType.SPOT:
            next_step = next_step + next_step * GridConst.SPOT_CLOSE_OFFSET_COEFF
        return order.order_price + next_step

    def calculate_order_price(
        self,
        index: int,
        ref_price: Decimal,
        position_side: PositionSide,
    ) -> Decimal:
        step = self._s._step
        strategy_pos_side = self._s.position_side
        offset = GridConst.GRID_FIRST_ORDER_OFFSET

        if index == 1 and strategy_pos_side == PositionSide.BOTH:
            base_price = (
                ref_price - offset
                if position_side == PositionSide.LONG
                else ref_price + offset
            )
            self._logger.info(
                f"base_price={base_price}, strategy_pos_side={strategy_pos_side}"
            )
        else:
            if position_side == PositionSide.LONG:
                base_price = ref_price - step
            else:
                base_price = ref_price + step

        half_step = step * GridConst.ORDER_PRICE_OFFSET_RATIO
        active_ids = self._s.order_manager.get_active_order_ids(position_side)
        if not active_ids:
            return base_price

        need_offset = False
        for oid in active_ids:
            o = self._s.order_manager.get_order(oid)
            if not o:
                continue
            if abs(base_price - o.avg_fill_price) < half_step:
                self._logger.info(
                    f"订单 {o.client_order_id} 价差过近 "
                    f"| 挂单均价={o.avg_fill_price} base={base_price}"
                )
                need_offset = True
                break

        if need_offset:
            base_price += half_step if position_side == PositionSide.LONG else -half_step

        return base_price

    async def build_snap_content(self) -> GridSnapMeta:
        state = self._s._state
        return GridSnapMeta(
            grid_center_price=state.center_price,
            step=self._s._step,
            current_grid_mode=self._s._current_grid_mode,
            last_rebuild_ts=state.last_rebuild_ts,
            is_rebuilding=self._s._is_rebuilding,
            risk_level=self.get_risk_level(),
            pending_adjust_count=len(state.tp_adjust_tasks),
            pending_refill_count=len(state.refill_tasks),
        )

    def get_risk_level(self) -> RiskLevel:
        try:
            active_order_ids = self._s.order_manager.get_active_order_ids()
            total = len(active_order_ids)
            if total >= self._s.max_hold_orders:
                return RiskLevel.WARNING

            level = self._s.risk_monitor.get_risk_level(self._s.stop_loss_ratio)
            if level >= RiskLevel.WARNING:
                self._logger.warning(f"[风控] 持仓风险过高 {level}")
            return level
        except Exception as e:
            self._logger.exception(f"风控计算异常: {e}")
            return RiskLevel.DANGER

    def can_open_new_grid_order(self, side: PositionSide) -> bool:
        if self.get_risk_level() >= RiskLevel.WARNING:
            return False

        total = len(self._s.order_manager.get_active_order_ids())
        if total >= self._s.max_hold_orders:
            self._logger.warning(
                f"[风控] 持仓数量达上限 {total}/{self._s.max_hold_orders}"
            )
            return False

        side_cnt = len(self._s.order_manager.get_active_order_ids(side))
        single_max = self._s._get_single_max_hold(side)
        if side_cnt >= single_max:
            self._logger.warning(
                f"{side.value}方向网格活跃档位已满({side_cnt}/{single_max})，禁止新增挂单"
            )
            return False

        return self._s.is_trend_allow_open(side)

    def is_bad_pos_scan_due(self) -> bool:
        now = self._s._get_current_time()
        return now >= self._s._last_bad_pos_tp_check_ts + GridConst.BAD_POS_SCAN_INTERVAL

    def calc_bad_position_adjust_params(
        self, order: OrderUpdateData, atr_1h: Decimal
    ) -> Optional[dict]:
        if atr_1h <= DECIMAL_ZERO:
            self._logger.warning(f'获取ATR异常，无法计算 TP 调整参数')
            return None

        center = self._s._state.center_price
        spread = abs(order.order_price - center)
        atr_ratio = spread / atr_1h
        converge_mult = self._s.factor_service.get_tp_converge_mult(atr_ratio)

        open_order = self._s.order_manager.processor.get_matched_open_order(order)
        if not open_order:
            self._logger.warning(
                f"未找到匹配的开仓订单，无法计算 TP 调整参数:{order}"
            )
            return None

        self._s._logger_debug_dump(
            f"📐 劣仓参数计算 | order={order.order_id} side={order.position_side.value} "
            f"order_price={order.order_price} center={center} spread={spread} "
            f"atr_1h={atr_1h} atr_ratio={atr_ratio:.4f} converge_mult={converge_mult}"
        )
        return self._quota.calc_bad_position_tp_adjust(
            order=order,
            grid_center_price=center,
            atr_1h=atr_1h,
            converge_mult=converge_mult,
            open_avg_price=open_order.avg_fill_price,
            allow_loss=self._s.is_allow_loss()
        )

    async def adjust_bad_positions_for_risk(self) -> bool:
        state = self._s._state
        if state.center_price <= DECIMAL_ZERO:
            self._logger.warning("⚠️ 中枢未计算完成，跳过劣仓巡检")
            return False

        atr_1h_avg = self._s.factor_service.atr_avg(KlineInterval.H1)
        if atr_1h_avg <= DECIMAL_ZERO:
            self._logger.warning("⚠️ ATR1h未计算完成，跳过劣仓巡检")
            return False

        if (
            self._s.factor_service.is_fast_price_pulse()
            or self._s.factor_service.is_rsi_extreme()
        ):
            self._logger.info("👀 脉冲/超买超卖行情，仅标记劣仓，不调整止盈")
            return False

        tp_order_ids = self._s.order_manager.get_pending_close_order_ids()
        if not tp_order_ids:
            return False

        adjusted_any = False
        for oid in tp_order_ids:
            order = self._s.order_manager.get_order(oid)
            if not order:
                continue

            params = self.calc_bad_position_adjust_params(order, atr_1h_avg)
            if not params:
                continue

            self._logger.info(
                f"👀 劣仓订单 {order.client_order_id} | 止盈={order.order_price} "
                f"中枢={state.center_price}"
            )
            adjusted_any = True
            await self.recreate_order_with_adjustment(order, params)
            await self._s._save_strategy_log(
                StrategyLogType.TP_ADJUST,
                message=f"订单 {order.client_order_id} 止盈 {order.order_price} → {params['new_tp']}",
                extra={
                    "order_id": order.order_id, 
                    "old_tp": str(order.order_price),
                    "new_tp": str(params["new_tp"]), 
                    "qty": str(params["total_qty"])
                },
            )
        if adjusted_any:
            await self._store.save_tp_adjust_tasks(state.tp_adjust_tasks)
        return adjusted_any

    async def create_side_grid_orders(
        self, side: PositionSide, per_qty: Decimal, levels: int
    ) -> None:
        if levels <= 0 or per_qty <= DECIMAL_ZERO:
            self._logger.info(
                f"{side.value} 无可用档位或单档量为0，跳过挂单 "
                f"levels={levels} per_qty={per_qty}"
            )
            return

        snap_content = await self.build_snap_content()
        is_long = side == PositionSide.LONG
        remark = (
            OrderSnapRemark.INIT_LONG_GRID_ORDERS
            if is_long
            else OrderSnapRemark.INIT_SHORT_GRID_ORDERS
        )
        order_side = OrderSide.BUY if is_long else OrderSide.SELL

        self._logger.info(
            f"create_side_grid_orders | side={side.value} per_qty={per_qty} levels={levels}"
        )

        price = await self._s.get_current_market_price()
        for i in range(1, levels + 1):
            price = self.calculate_order_price(i, price, side)
            client_order_id = await self._s._place_order_common(
                side=order_side,
                quantity=per_qty,
                order_type=OrderType.LIMIT,
                position_side=side,
                price=price,
            )
            await self._s._build_order_snap(
                remark, client_order_id, OrderOperateType.OPEN, snap_content
            )

    async def place_close_order_for_filled(self, order: OrderUpdateData) -> None:
        if self._s._step <= DECIMAL_ZERO:
            self._logger.warning("⚠️ 步长异常，跳过平仓单挂单")
            return

        price = self.calc_next_close_price(order)
        active_cnt = len(
            self._s.order_manager.get_active_order_ids(order.position_side)
        )

        self._logger.info(
            f"挂平仓单 | side={order.position_side} hold={active_cnt} "
            f"price={price} qty={order.executed_qty}"
        )

        client_order_id = await self._s._place_single_order(
            side=OrderSide.SELL
            if order.position_side == PositionSide.LONG
            else OrderSide.BUY,
            quantity=self._s._cal_close_quantity(order),
            order_type=OrderType.LIMIT,
            position_side=order.position_side,
            price=price,
            client_order_id=generate_client_order_id(
                open_client_order_id=order.client_order_id
            ),
        )
        await self._s._build_order_snap(
            OrderSnapRemark.FILLED_PLACE_TP_CLOSE,
            client_order_id,
            OrderOperateType.CLOSE,
        )

    async def append_farthest_side_open_order(self, order: OrderUpdateData) -> None:
        side = order.position_side
        if not self.can_open_new_grid_order(side):
            self._logger.warning(f"⚠️ 最大持仓数量已满，跳过最远端补开仓单: {side}")
            return

        new_step = self.calc_next_open_step(order)
        price = self._s.order_manager.get_farthest_open_price(
            side, order.order_price, new_step
        )
        current_price = await self._s.get_current_market_price()
        min_notional = self._s.market_service.calc_min_order_notional(current_price)
        per_qty = self._s._calc_quantity(side, min_notional)

        self._logger.info(
            f"挂最远端开仓单 | {side} {per_qty} {price} {new_step}"
        )
        client_order_id = await self._s._place_single_order(
            side=get_order_side(side, False),
            quantity=per_qty,
            order_type=OrderType.LIMIT,
            position_side=side,
            price=price,
        )
        await self._s._build_order_snap(
            OrderSnapRemark.APPEND_FARTHEST_OPEN_ORDER,
            client_order_id,
            OrderOperateType.OPEN,
        )
        await self._s._save_strategy_log(
            StrategyLogType.ORDER_REFILL,
            message=f"补挂最远端开仓单 | {side.value} 数量={per_qty} 价格={price}",
            extra={"client_order_id": client_order_id, "side": side.value, "price": str(price)}
        )

    async def recreate_order_with_adjustment(
        self, order: OrderUpdateData, params: dict
    ) -> None:
        total_qty = Decimal(params.get("total_qty", DECIMAL_ZERO))
        new_tp = Decimal(params.get("new_tp", DECIMAL_ZERO))

        await self._s.cancel_order(order.order_id)
        await self._s._build_order_snap(
            OrderSnapRemark.CANCEL_TP_FOR_BAD_POS,
            order.client_order_id,
            OrderOperateType.CANCEL,
        )
        self._s._state.tp_adjust_tasks.append(
            TpAdjustTask(
                order_id=order.order_id,
                client_order_id=order.client_order_id,
                new_tp=new_tp,
                total_qty=total_qty,
                create_ts=self._s._get_current_time(),
            )
        )

    async def rebuild_tp_pending_orders(self) -> None:
        state = self._s._state
        tasks = state.tp_adjust_tasks
        self._logger.info(f"调整止盈订单挂单, length={len(tasks)}")
        if not tasks:
            return

        snap_content = await self.build_snap_content()
        for task in tasks:
            if not task.order_id or not task.client_order_id:
                self._logger.error(f"无 client_order_id: {task.client_order_id}")
                continue

            order = self._s.order_manager.get_order(task.order_id)
            if not order:
                self._logger.error(f"无 order_id: {task.order_id}")
                continue

            new_order: OrderUpdateData = deepcopy(order)
            new_order.client_order_id = refresh_close_client_order_id(
                task.client_order_id
            )
            new_order.order_price = task.new_tp
            new_order.order_qty = task.total_qty

            await self._s._build_order_snap(
                OrderSnapRemark.REBUILD_TP_PENDING,
                new_order.client_order_id,
                OrderOperateType.CLOSE,
                snap_content,
            )
            self._logger.info(
                f"重建止盈单 原ID={order.client_order_id} 新ID={new_order.client_order_id}"
            )
            await self._s._place_order_common(
                side=get_order_side(new_order.position_side, True),
                quantity=new_order.order_qty,
                order_type=OrderType.LIMIT,
                position_side=new_order.position_side,
                price=new_order.order_price,
                client_order_id=new_order.client_order_id,
            )

        self._logger.info(f"before clear id={id(tasks)}, state id={id(state.tp_adjust_tasks)}")
        tasks.clear()
        self._logger.info(f"after clear len={len(tasks)}, state len={len(state.tp_adjust_tasks)}")
        self._logger.info(f"[rebuild_tp] 准备保存到 Redis, tasks={tasks}")
        await self._store.save_tp_adjust_tasks(tasks)

    async def cancel_all_open_pending_orders(self, clear_side: PositionSide) -> None:
        # self._logger.debug(f"[撤单] 取消全部开仓挂单: {clear_side}")
        target_pending = self._s.order_manager.get_pending_open_order_ids(clear_side)
        if not target_pending:
            # self._logger.debug(f"[撤单] 暂无开仓挂单: {clear_side}")
            return

        snap_content = await self.build_snap_content()
        for oid in target_pending:
            client_order_id = self._s.order_manager.get_client_order_id(oid)
            await self._s._build_order_snap(
                OrderSnapRemark.CANCEL_OPEN_PENDING_ORDERS,
                client_order_id,
                OrderOperateType.CANCEL,
                snap_content,
            )
        await self._s.cancel_all_open_pending_orders(clear_side)

    async def execute_pending_refill_slots(self, order: OrderUpdateData) -> bool:
        state = self._s._state
        if not order or not state.refill_tasks:
            return False

        match_item = next(
            (t for t in state.refill_tasks if t.order_id == order.order_id),
            None,
        )
        if not match_item:
            self._logger.info(
                f"ℹ️ 无待补单记录 order_id={order.order_id}"
            )
            return False

        match_order = self._s.order_manager.get_order(match_item.order_id)
        if not match_order:
            self._logger.info(
                f"ℹ️ 无对应订单 order_id={order.order_id}"
            )
            return False

        try:
            client_order_id = await self._s._place_single_order(
                side=get_order_side(match_order.position_side, False),
                quantity=match_order.order_qty,
                order_type=OrderType.LIMIT,
                position_side=match_order.position_side,
                price=match_item.open_price,
            )
            await self._s._build_order_snap(
                OrderSnapRemark.REFILL_GRID_SLOT,
                client_order_id,
                OrderOperateType.OPEN,
            )
            state.refill_tasks.remove(match_item)
            await self._store.save_refill_tasks(state.refill_tasks)
            self._logger.info(
                f"✅ 恢复对称结构 执行挂单 | order_id={order.order_id}, "
                f"price={match_item.open_price}"
            )
            await self._s._save_strategy_log(
                StrategyLogType.ORDER_REFILL,
                message=f"恢复对称结构补单 | {match_order.position_side.value} 价格={match_item.open_price}",
                extra={"client_order_id": client_order_id, "price": str(match_item.open_price)}
            )
            return True
        except Exception as e:
            self._logger.exception(f"❌ 恢复对称结构失败: {e}")
            return False

    async def resubmit_grid_after_close(self, order: OrderUpdateData) -> None:
        if not order.is_close:
            return

        if not self.can_open_new_grid_order(order.position_side):
            self._logger.warning(
                f"can_open_new_grid_order 禁止新开网格订单: {order}"
            )
            return

        next_step = self.calc_next_open_step(order)
        open_price = self.calc_next_open_price(order, next_step)
        self._logger.debug(
            f"resubmit_after_close 开仓价={open_price} side={order.position_side.name}"
        )

        near = self._s.order_manager.get_near_pending_open(
            order.position_side, open_price, next_step * GridConst.DEV_RATION
        )
        if near is not None:
            self._logger.info(
                f"附近已有待开挂单，跳过补层 | near_id={near} open_price={open_price}"
            )
            return

        pending_ids = self._s.order_manager.get_pending_open_order_ids(
            order.position_side
        )
        max_pending = (
            GridConst.MAX_LONG_OPEN
            if order.position_side == PositionSide.LONG
            else GridConst.MAX_SHORT_OPEN
        )
        if len(pending_ids) <= max_pending - 1:
            self._logger.info(
                f"挂单未达上限，直接新开 | pending={len(pending_ids)}/{max_pending}"
            )
            try:
                await self._s._place_single_order(
                    side=get_order_side(order.position_side, False),
                    quantity=order.executed_qty,
                    order_type=OrderType.LIMIT,
                    position_side=order.position_side,
                    price=open_price,
                )
            except Exception as e:
                self._logger.exception(f"自动补单失败: {e}")
            return

        self._logger.info(
            f"挂单达上限 {len(pending_ids)}/{max_pending}，执行远端置换"
        )
        far_order_id: Optional[str] = None
        far_price = DECIMAL_ZERO
        for oid in pending_ids:
            o = self._s.order_manager.get_order(oid)
            if not o:
                continue
            if order.position_side == PositionSide.SHORT:
                if far_order_id is None or o.order_price > far_price:
                    far_price, far_order_id = o.order_price, oid
            else:
                if far_order_id is None or o.order_price < far_price:
                    far_price, far_order_id = o.order_price, oid

        if far_order_id is None:
            self._logger.warning("无可撤销的远端挂单，终止补层")
            return

        state = self._s._state
        state.refill_tasks.append(
            RefillRepostTask(order_id=far_order_id, open_price=open_price)
        )
        await self._store.save_refill_tasks(state.refill_tasks)
        self._logger.info(
            f"加入待置换补仓 far_id={far_order_id} far_price={far_price} "
            f"new_open={open_price}"
        )
        await self._s.cancel_order(far_order_id)
        await self._s._build_order_snap(
            OrderSnapRemark.CANCEL_OPEN_FOR_REPLACE,
            self._s.order_manager.get_client_order_id(far_order_id),
            OrderOperateType.CANCEL,
        )

    async def place_single_side_grid(self, side: PositionSide) -> None:
        total = len(self._s.order_manager.get_active_order_ids())
        if total >= self._s.max_hold_orders:
            self._logger.warning(
                f"[风控] 持仓数量达上限 {total}/{self._s.max_hold_orders}"
            )
            return

        current_price = await self._s.get_current_market_price()
        min_notional = self._s.market_service.calc_min_order_notional(current_price)
        per_qty = self._s._calc_quantity(side, min_notional)

        adx_val = self._s.factor_service.adx(KlineInterval.H4)
        active_cnt = len(self._s.order_manager.get_active_order_ids(side))
        single_max = self._s._get_single_max_hold(side)
        max_levels = self._quota.calc_max_open_levels(
            adx_val, side, single_max, active_cnt
        )

        self._logger.info(
            f"✅ place_single_side_grid | step={self._s._step} price={current_price} "
            f"side={side.value} levels={max_levels} per_qty={per_qty}"
        )
        await self.create_side_grid_orders(side, per_qty, max_levels)

    async def handle_fill(self, order: OrderUpdateData) -> None:
        if self._s.status != StrategyInstanceStatus.RUNNING:
            self._logger.debug("策略未运行，跳过成交处理")
            return

        if not order or order.order_status not in (
            OrderStatus.FILLED,
            OrderStatus.CANCELED,
        ):
            return

        if is_filled_order(order.order_status):
            await self._log_order_filled(order)
        elif is_canceled_order(order.order_status):
            await self._log_order_canceled(order)

        can_place = self._s._can_place_order(order.position_side)
        if not can_place:
            self._logger.warning(
                f"当前模式不允许挂单: {order.position_side}, mode={self._s._current_grid_mode}"
            )

        if is_canceled_order(order.order_status):
            if can_place and self._s._state.refill_tasks:
                await self.execute_pending_refill_slots(order)
            return

        if order.is_close:
            if can_place:
                await self.resubmit_grid_after_close(order)
            self._logger.info(
                f"✅ 平仓成交 | {order.order_id} {order.position_side}"
            )
            return

        await self.place_close_order_for_filled(order)
        if can_place:
            await self.append_farthest_side_open_order(order)

    async def _log_order_filled(self, order: OrderUpdateData) -> None:
        """封装开/平仓成交日志"""
        await self._s._save_strategy_log(
            StrategyLogType.ORDER_CLOSE_FILLED if order.is_close else StrategyLogType.ORDER_OPEN_FILLED,
            message=f"{'平仓' if order.is_close else '开仓'}成交 | {order.position_side.value} "
                    f"{order.executed_qty}@{order.avg_fill_price}",
            extra={
                "order_id": order.order_id, 
                "client_order_id": order.client_order_id,
                "side": order.position_side.value, 
                "price": str(order.avg_fill_price),
                "qty": str(order.executed_qty), 
                "is_close": order.is_close
            },
        )

    async def _log_order_canceled(self, order: OrderUpdateData) -> None:
        """封装订单被取消日志"""
        await self._s._save_strategy_log(
            StrategyLogType.ORDER_CANCELED,
            message=f"订单被取消 | {order.position_side.value} "
                    f"价格={order.order_price} 数量={order.order_qty}",
            extra={
                "order_id": order.order_id, 
                "client_order_id": order.client_order_id,
                "side": order.position_side.value, 
                "price": str(order.order_price),
                "qty": str(order.order_qty),
            },
        )
