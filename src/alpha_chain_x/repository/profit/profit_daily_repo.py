# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.pydantic_models.response.profit_resp import StrategyProfitDailyListResp, StrategyProfitDailySchema
from alpha_chain_x.models.sql_models.strategy_profit_daily import StrategyProfitDaily


class StrategyProfitDailyRepo:
    orm_table = StrategyProfitDaily
    out_dto = StrategyProfitDailyListResp

    @classmethod
    async def get_profit_daily_list(cls, strategy_id: str, user_id: int) -> Optional[StrategyProfitDailyListResp]:
        async with get_async_session() as session:
            profit_dailys = await async_find_by_fields(
                model_class=cls.orm_table,
                return_list=True,
                session=session,
                order_by=["-date"],
                strategy_id=strategy_id,
                user_id=user_id
            )

            if not profit_dailys:
                return cls.out_dto(profit_list=[])

            items = [StrategyProfitDailySchema.model_validate(row) for row in profit_dailys]
            return cls.out_dto(profit_list=items)