# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Callable, Dict, Optional

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.enums.grid_enums import GridConst
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.pydantic_models.internal.strategy.grid_models import GridTier, get_atr_shift_rule, get_grid_tier_by_adx


class GridQuotaCalculator:
    """
    网格纯数值计算服务
    职责：下单量、网格步长、最大档位、中枢重算、劣仓止盈调价
    """
    def __init__(self, logger: UvicLogger, debug_dump: Callable[[str], None]):
        self.logger = logger
        self.debug_dump = debug_dump

    def calc_single_quantity(
        self,
        order_capital: Decimal,
        single_max_open: int,
        grid_center_price: Decimal,
        leverage: int,
        min_order_notional: Decimal,
        pool_ratio: Decimal,
    ) -> Decimal:
        """计算单档开仓数量（纯计算，不含模式判断）"""
        if order_capital <= DECIMAL_ZERO or single_max_open <= 0:
            return DECIMAL_ZERO
        if grid_center_price <= DECIMAL_ZERO:
            return DECIMAL_ZERO
        if pool_ratio <= DECIMAL_ZERO:
            return DECIMAL_ZERO

        side_pool = order_capital * pool_ratio

        per_investment = (side_pool / single_max_open) * leverage
        if per_investment < min_order_notional:
            self.logger.info(f"per_investment: {per_investment}, min_order_notional: {min_order_notional}")
            per_investment = min_order_notional

        self.logger.info(
            f"side_pool: {side_pool}, max_open: {single_max_open}, "
            f"per_investment: {per_investment}, pool_ratio: {pool_ratio}"
        )
        single_qty = per_investment / grid_center_price
        return single_qty

    def calc_max_open_levels(
        self,
        adx: Decimal,
        side: PositionSide,
        max_side_hold: int,
        active_side_count: int,
    ) -> int:
        """
        统一计算多/空头可新增网格档位
        :param adx: H4 ADX数值
        :param side: 持仓方向 LONG/SHORT
        :param max_side_hold: 当前方向最大允许持仓档位
        :param active_side_count: 当前已占用活跃档位
        :return: 本次可新开档位数量 >=0
        """
        tier: GridTier = get_grid_tier_by_adx(adx)
        max_can_fill = max_side_hold - active_side_count

        # 根据方向取对应全局最大开仓限制
        if side == PositionSide.LONG:
            global_max = GridConst.MAX_LONG_OPEN
        else:
            global_max = GridConst.MAX_SHORT_OPEN

        levels = min(global_max, max_can_fill, tier.trend_levels)
        return max(0, levels)

    def calc_new_grid_center_price(
        self,
        indicators: SymbolIndicators,
        old_center: Decimal,
        current_price: Decimal,
    ) -> Decimal:
        """根据ATR移位规则计算新网格中枢价"""
        h4 = indicators.h4
        adx_4h = h4.adx
        atr_4h_avg = h4.ATR_AVG

        rule = get_atr_shift_rule(adx_4h)
        multi = rule.atr_threshold_multi
        if multi >= Decimal("999"):
            return old_center

        threshold = atr_4h_avg * multi
        price_diff = abs(current_price - old_center)

        self.logger.info(
            f"calc_new_grid_center_price: "
            f"adx_4h={adx_4h:.2f}, "
            f"threshold={threshold:.2f}, "
            f"price_diff={price_diff:.2f}, "
            f"old_center={old_center:.2f}, "
            f"current_price={current_price:.2f}, "
            f"atr_4h_avg={atr_4h_avg:.2f}, "
            f"rule: {rule}"
        )
        # 偏离不足阈值，不更新中枢
        if price_diff < threshold:
            return old_center

        # 价格高于旧中枢：向上移位；低于则向下移位
        if current_price > old_center:
            return min(old_center + threshold, current_price)
        else:
            return max(old_center - threshold, current_price)

    def calc_bad_position_tp_adjust(
        self,
        order: OrderUpdateData,
        grid_center_price: Decimal,
        atr_1h: Decimal,
        converge_mult: Decimal,
        open_avg_price: Decimal,
        allow_loss: bool = False,
    ) -> Optional[Dict[str, Decimal]]:
        pos_side = order.position_side
        center = grid_center_price
        oid = getattr(order, "client_order_id", order.order_id)

        # ========== 前置合法性校验 ==========
        if converge_mult <= DECIMAL_ZERO:
            return None
        if atr_1h <= DECIMAL_ZERO:
            self.logger.warning(f"ATR值无效，跳过 | order={oid} atr_1h={atr_1h}")
            return None
        if center <= DECIMAL_ZERO:
            self.logger.warning(f"中枢价无效，跳过 | order={oid} center={center}")
            return None

        total_qty = order.order_qty
        if total_qty <= DECIMAL_ZERO:
            self.logger.warning(f"止盈单委托数量无效，跳过 | order={oid} total_qty={total_qty}")
            return None

        origin_tp = order.order_price
        if origin_tp <= DECIMAL_ZERO:
            self.logger.warning(f"原始止盈价无效，跳过 | order={oid} origin_tp={origin_tp}")
            return None

        # 保本模式下必须要有有效成本；允许亏损模式成本可以存在（用于后续亏损上限）
        if not allow_loss and open_avg_price <= DECIMAL_ZERO:
            self.logger.warning(f"保本模式下开仓成本无效，跳过劣仓调整 | order={oid}")
            return None

        raw_tp: Decimal
        bound_ref: Decimal
        new_tp: Decimal

        if pos_side == PositionSide.LONG:
            raw_tp = origin_tp - atr_1h * converge_mult
            bound_ref = center + atr_1h
            if allow_loss:
                new_tp = max(raw_tp, bound_ref)
            else:
                new_tp = max(raw_tp, bound_ref, open_avg_price)

            if new_tp >= origin_tp:
                self.logger.warning(
                    f"多单止盈未满足下调条件，跳过 | order={oid} allow_loss:{allow_loss}"
                    f"origin_tp={origin_tp} new_tp={new_tp}"
                )
                return None
        else:
            raw_tp = origin_tp + atr_1h * converge_mult
            bound_ref = center - atr_1h
            if allow_loss:
                new_tp = min(raw_tp, bound_ref)
            else:
                new_tp = min(raw_tp, bound_ref, open_avg_price)

            if new_tp <= origin_tp:
                self.logger.warning(
                    f"空单止盈未满足上调条件，跳过 | order={oid} "
                    f"origin_tp={origin_tp} new_tp={new_tp}"
                )
                return None

        self.logger.info(
            f"劣仓止盈收敛 | order={oid} side={pos_side.value} "
            f"allow_loss={allow_loss} origin_tp={origin_tp} raw_tp={raw_tp} "
            f"bound_ref={bound_ref} open_avg={open_avg_price} new_tp={new_tp} "
            f"qty={total_qty} center={center} atr_1h={atr_1h} converge_mult={converge_mult}"
        )

        return {
            "total_qty": total_qty,
            "new_tp": new_tp,
        }