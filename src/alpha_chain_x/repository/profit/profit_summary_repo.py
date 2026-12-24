# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.pydantic_models.response.profit_resp import StrategyProfitSummaryResp
from alpha_chain_x.models.sql_models.strategy_profit_summary import StrategyProfitSummary


class StrategyProfitSummaryRepo:
    orm_table = StrategyProfitSummary
    out_dto = StrategyProfitSummaryResp


    @classmethod
    async def get_profit_summary(cls, strategy_id: str, user_id: int) -> StrategyProfitSummaryResp:
        async with get_async_session() as session:
            profit_summary = await async_find_by_fields(
                model_class=cls.orm_table,
                return_list=False,
                session=session,
                to_model=cls.out_dto,
                strategy_id=strategy_id,
                user_id=user_id
            )

            return profit_summary