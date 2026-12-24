# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

# 历史策略（历史、回测、日志）
from alpha_chain_x.core.strategy.manager.order_manager import OrderManager
from alpha_chain_x.core.strategy.order.order_processor import OrderStateStore
from alpha_chain_x.core.strategy.order.order_state_store import OrderProcessor
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.pydantic_models.internal.exchange.order import DbOrderUpdateData
from alpha_chain_x.models.pydantic_models.response.strategy.history_response import StrategyHistoryListResp
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import (
    StrategyPositionGroupBase,
    StrategyPositionListResp,
)
from alpha_chain_x.repository.order.order_repo import OrderRepo
from alpha_chain_x.repository.strategy.history_repo import StrategyHistoryRepo
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class StrategyHistoryService:
    async def list_user_strategy_history(
        self,
        api_id: int,
        user_id: int,
        page: int,
        page_size: int,
    ) -> StrategyHistoryListResp:
        try:
            history_list = await StrategyHistoryRepo.get_history_list(api_id, user_id, page, page_size)
            return history_list
        except Exception as e:
            logger.exception(
                f"查询用户历史策略列表失败 user_id={user_id}, api_id={api_id}, page={page}"
            )
            raise e

    async def build_strategy_history_position_overview(
        self,
        strategy_id: str,
        user_id: int,
    ) -> StrategyPositionListResp:
        try:
            raw_orders: list[DbOrderUpdateData] = await OrderRepo.get_strategy_orders(
                strategy_id, user_id
            )
            latest_orders = OrderManager.deduplicate_raw_orders(raw_orders, logger)
            if not latest_orders:
                return StrategyPositionListResp(
                    total_count=0,
                    strategy_id=strategy_id,
                    position_list={},
                    long_active_order_ids=[],
                    short_active_order_ids=[],
                    pending_long_open_order_ids=[],
                    pending_short_open_order_ids=[],
                    pending_long_close_order_ids=[],
                    pending_short_close_order_ids=[],
                    long_close_open_order_ids=[],
                    long_close_close_order_ids=[],
                    short_close_open_order_ids=[],
                    short_close_close_order_ids=[],
                    canceled_long_open_order_ids=[],
                    canceled_short_open_order_ids=[],
                    canceled_long_close_order_ids=[],
                    canceled_short_close_order_ids=[],
                )

            temp_store = OrderStateStore()
            temp_processor = OrderProcessor(temp_store, logger)
            for od in latest_orders.values():
                await temp_processor.process(od)

            base = StrategyPositionGroupBase(
                total_count=len(temp_store.registry),
                strategy_id=strategy_id,
                long_active_order_ids=temp_store.get_active_ids_sorted(PositionSide.LONG),
                short_active_order_ids=temp_store.get_active_ids_sorted(PositionSide.SHORT),
                pending_long_open_order_ids=temp_store.get_pending_ids_sorted(PositionSide.LONG, False),
                pending_short_open_order_ids=temp_store.get_pending_ids_sorted(PositionSide.SHORT, False),
                pending_long_close_order_ids=temp_store.get_pending_ids_sorted(PositionSide.LONG, True),
                pending_short_close_order_ids=temp_store.get_pending_ids_sorted(PositionSide.SHORT, True),
                long_close_open_order_ids=temp_store.get_closed_open_ids_sorted(PositionSide.LONG),
                long_close_close_order_ids=temp_store.get_closed_close_ids_sorted(PositionSide.LONG),
                short_close_open_order_ids=temp_store.get_closed_open_ids_sorted(PositionSide.SHORT),
                short_close_close_order_ids=temp_store.get_closed_close_ids_sorted(PositionSide.SHORT),
                canceled_long_open_order_ids=temp_store.get_canceled_ids_sorted(PositionSide.LONG, False),
                canceled_short_open_order_ids=temp_store.get_canceled_ids_sorted(PositionSide.SHORT, False),
                canceled_long_close_order_ids=temp_store.get_canceled_ids_sorted(PositionSide.LONG, True),
                canceled_short_close_order_ids=temp_store.get_canceled_ids_sorted(PositionSide.SHORT, True),
            )
            return StrategyPositionListResp(
                **base.model_dump(),
                position_list=temp_store.registry,
            )
        except Exception as e:
            logger.exception(f"查询策略历史订单解析失败 strategy_id={strategy_id}, user_id={user_id}")
            raise e
