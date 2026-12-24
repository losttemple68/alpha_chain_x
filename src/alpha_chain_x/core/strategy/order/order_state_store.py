# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional

from alpha_chain_x.models.enums.consts import MIN_QTY_EPSILON
from alpha_chain_x.core.strategy.order.order_processor import OrderStateStore
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.order_enum import OrderStatus
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.utils.order_utils import (
    get_open_client_id_from_close,
    is_canceled_order,
    is_expired_order,
    is_filled_order,
    is_new_order,
)


class OrderProcessor:
    """
    订单状态机处理器
    职责：
        1. 根据订单状态变更驱动 OrderStateStore 索引更新
        2. 平仓单匹配开仓单、数量校验
        3. 纯规则计算，无 DB、无交易所 API、无策略启停
    """

    def __init__(self, store: OrderStateStore, logger: UvicLogger) -> None:
        self.store = store
        self.logger = logger

    def get_matched_open_order(self, close_order: OrderUpdateData) -> Optional[OrderUpdateData]:
        """平仓单匹配对应的开仓单（client_order_id 规则）"""
        try:
            open_cid = get_open_client_id_from_close(close_order.client_order_id)
            if not open_cid:
                self.logger.error(f"平仓订单未关联对应开仓单 {close_order}")
                return None

            for od in self.store.registry.values():
                if od and od.client_order_id == open_cid:
                    return od

            self.logger.error(
                f"未查询到关联开仓订单 cid:{open_cid}, close_client_order_id:{close_order.client_order_id}"
            )
            return None
        except Exception as e:
            self.logger.exception(f"开平订单匹配异常: {str(e)}")
            return None

    def validate_close_quantity(self, open_order: OrderUpdateData, close_order: OrderUpdateData) -> bool:
        """开平数量校验，和原有逻辑对齐"""
        qty_diff = abs(open_order.executed_qty - close_order.order_qty)
        return qty_diff <= MIN_QTY_EPSILON

    async def match_close_order(self, close_order: OrderUpdateData) -> None:
        """处理平仓成交，配对开仓单、更新索引；失败打日志，不抛异常"""
        open_order = self.get_matched_open_order(close_order)
        if not open_order:
            return

        if not self.validate_close_quantity(open_order, close_order):
            self.logger.error(f"开仓平仓数量不匹配 开:{open_order} 平:{close_order}")
            # 原逻辑：数量不匹配时清空该方向全部 active 持仓并标记平仓
            active_ids = self.store.get_active_ids(open_order.position_side)
            for oid in active_ids:
                self.store.unmark_active(open_order.position_side, oid)
                self.store.record_closed_pair(open_order.position_side, oid, close_order.order_id)
            return

        self.store.unmark_active(open_order.position_side, open_order.order_id)
        self.store.record_closed_pair(open_order.position_side, open_order.order_id, close_order.order_id)

    async def process(self, order: OrderUpdateData) -> bool:
        order_id = order.order_id
        if not order_id:
            self.logger.warning(f"订单 ID 为空 order: {order}")
            return False

        # 更新注册表
        self.store.upsert_order(order_id, order)
        side = order.position_side
        is_close = order.is_close

        if is_new_order(order.order_status):
            # 新建挂单，标记 pending
            self.store.mark_pending(side, is_close, order_id)
            return True

        if is_canceled_order(order.order_status):
            self.store.unmark_pending(side, is_close, order_id)
            self.store.mark_canceled(side, is_close, order_id)
            return True

        if is_expired_order(order.order_status):
            if order.order_status == OrderStatus.EXPIRED:
                self.logger.info(f"订单常规过期 EXPIRED order_id={order_id}, executed_qty={order.executed_qty}")
            else:
                self.logger.warning(
                    f"订单 STP 自成交拦截 EXPIRED_IN_MATCH order_id={order_id}, executed_qty={order.executed_qty}"
                )
            self.store.unmark_pending(side, is_close, order_id)
            self.store.mark_canceled(side, is_close, order_id)
            return True

        if is_filled_order(order.order_status):
            # 成交：先移出 pending
            self.store.unmark_pending(side, is_close, order_id)
            if not is_close:
                # 开仓成交 -> 加入 active 持仓
                self.store.mark_active(side, order_id)
            else:
                # 平仓成交 -> 配对开仓单
                await self.match_close_order(order)
            return True

        return True
