# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from collections import defaultdict
from typing import Dict, Iterable, Optional, Set

from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.pydantic_models.internal.exchange.order import (
    OrderGroupKey,
    OrderUpdateData,
)


class OrderStateStore:
    """
    纯内存订单索引存储
    职责：存放订单本体 + 维护多维度 id 索引集合
    无业务逻辑、无 IO、无日志
    """

    def __init__(self) -> None:
        # 订单注册表 order_id -> 订单详情
        self.registry: Dict[str, OrderUpdateData] = {}

        # 【待成交挂单】 NEW 状态挂单
        # key: (side, is_close)
        self.pending: Dict[OrderGroupKey, Set[str]] = defaultdict(set)
        # 【有效持仓】开仓成交、尚未被平仓吃掉的开仓单
        self.active: Dict[PositionSide, Set[str]] = defaultdict(set)
        # 【已取消/过期】开平取消单
        self.canceled: Dict[OrderGroupKey, Set[str]] = defaultdict(set)
        # 【平仓配对记录】
        self.closed_open: Dict[PositionSide, Set[str]] = defaultdict(set)  # 被平掉的开仓单 id
        self.closed_close: Dict[PositionSide, Set[str]] = defaultdict(set)  # 平仓成交单 id

    def upsert_order(self, order_id: str, data: OrderUpdateData) -> None:
        self.registry[order_id] = data

    def get_order(self, order_id: str) -> Optional[OrderUpdateData]:
        return self.registry.get(order_id)

    def remove_from_all_index(self, order_id: str) -> None:
        """从所有索引集合中移除该 order_id，不会抛异常"""
        for store in (
            self.pending.values(),
            self.active.values(),
            self.canceled.values(),
            self.closed_open.values(),
            self.closed_close.values(),
        ):
            for s in store:
                s.discard(order_id)

    # ========== 标记接口 ==========
    def mark_pending(self, side: PositionSide, is_close: bool, order_id: str) -> None:
        self.pending[OrderGroupKey(side, is_close)].add(order_id)

    def unmark_pending(self, side: PositionSide, is_close: bool, order_id: str) -> None:
        self.pending[OrderGroupKey(side, is_close)].discard(order_id)

    def mark_active(self, side: PositionSide, order_id: str) -> None:
        self.active[side].add(order_id)

    def unmark_active(self, side: PositionSide, order_id: str) -> None:
        self.active[side].discard(order_id)

    def mark_canceled(self, side: PositionSide, is_close: bool, order_id: str) -> None:
        self.canceled[OrderGroupKey(side, is_close)].add(order_id)

    def record_closed_pair(self, side: PositionSide, open_id: str, close_id: str) -> None:
        self.closed_open[side].add(open_id)
        self.closed_close[side].add(close_id)

    # ========== 私有辅助：统一过滤提取 id 集合 ==========
    @staticmethod
    def _filter_by_side(
        mapping: Dict[PositionSide, Set[str]],
        side: Optional[PositionSide],
    ) -> Set[str]:
        result: Set[str] = set()
        for key, oid_set in mapping.items():
            if side is not None and key != side:
                continue
            result.update(oid_set)
        return result

    @staticmethod
    def _filter_by_group_key(
        mapping: Dict[OrderGroupKey, Set[str]],
        side: Optional[PositionSide],
        is_close: Optional[bool],
    ) -> Set[str]:
        result: Set[str] = set()
        for key, oid_set in mapping.items():
            if side is not None and key.side != side:
                continue
            if is_close is not None and key.is_close != is_close:
                continue
            result.update(oid_set)
        return result

    # ========== 查询接口（返回 list，兼容上层） ==========
    def get_pending_ids(
        self,
        side: Optional[PositionSide] = None,
        is_close: Optional[bool] = None,
    ) -> list[str]:
        return list(self._filter_by_group_key(self.pending, side, is_close))

    def get_pending_ids_sorted(
        self,
        side: Optional[PositionSide] = None,
        is_close: Optional[bool] = None,
        reverse: bool = True,
    ) -> list[str]:
        ids = self.get_pending_ids(side, is_close)
        return self.sort_ids_by_time(ids, reverse)

    def get_active_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return list(self._filter_by_side(self.active, side))

    def get_active_ids_sorted(
        self,
        side: Optional[PositionSide] = None,
        reverse: bool = True,
    ) -> list[str]:
        ids = self.get_active_ids(side)
        return self.sort_ids_by_time(ids, reverse)

    def get_canceled_ids(
        self,
        side: Optional[PositionSide] = None,
        is_close: Optional[bool] = None,
    ) -> list[str]:
        return list(self._filter_by_group_key(self.canceled, side, is_close))

    def get_canceled_ids_sorted(
        self,
        side: Optional[PositionSide] = None,
        is_close: Optional[bool] = None,
        reverse: bool = True,
    ) -> list[str]:
        ids = self.get_canceled_ids(side, is_close)
        return self.sort_ids_by_time(ids, reverse)

    def get_closed_open_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return list(self._filter_by_side(self.closed_open, side))

    def get_closed_open_ids_sorted(
        self,
        side: Optional[PositionSide] = None,
        reverse: bool = True,
    ) -> list[str]:
        ids = self.get_closed_open_ids(side)
        return self.sort_ids_by_time(ids, reverse)

    def get_closed_close_ids(self, side: Optional[PositionSide] = None) -> list[str]:
        return list(self._filter_by_side(self.closed_close, side))

    def get_closed_close_ids_sorted(
        self,
        side: Optional[PositionSide] = None,
        reverse: bool = True,
    ) -> list[str]:
        ids = self.get_closed_close_ids(side)
        return self.sort_ids_by_time(ids, reverse)

    def iter_active_orders(self, side: Optional[PositionSide] = None) -> Iterable[OrderUpdateData]:
        """通用迭代器：遍历有效持仓开仓订单，过滤 is_close"""
        for oid in self.get_active_ids(side):
            od = self.get_order(oid)
            if od and not od.is_close:
                yield od

    def clear_all(self) -> None:
        self.registry.clear()
        self.pending.clear()
        self.active.clear()
        self.canceled.clear()
        self.closed_open.clear()
        self.closed_close.clear()

    def sort_ids_by_time(self, order_ids: list[str], reverse: bool = True) -> list[str]:
        """
        根据订单时间排序 ID 列表
        :param order_ids: 原始 id 列表
        :param reverse: True=时间倒序（新的在前）
        :return: 排序后的 id 列表，找不到订单的放末尾
        """
        items = []
        for oid in order_ids:
            od = self.get_order(oid)
            if od is not None:
                items.append((oid, od.trade_time))
            else:
                items.append((oid, 0))

        items.sort(key=lambda x: x[1], reverse=reverse)
        return [oid for oid, _ in items]
