# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.models.pydantic_models.internal.exchange.order import DbOrderUpdateData
from alpha_chain_x.models.sql_models.strategy_order import StrategyOrder


class OrderRepo:
    orm_table = StrategyOrder
    out_dto = DbOrderUpdateData


    @classmethod
    async def get_strategy_orders(cls, strategy_id: str, user_id: int)->list[DbOrderUpdateData]:
        raw_orders = await async_find_by_fields(
            model_class=StrategyOrder,
            strategy_id=strategy_id,
            user_id=user_id,
            return_list=True,
            order_by=["id"],
            to_model=DbOrderUpdateData
        )
        return raw_orders