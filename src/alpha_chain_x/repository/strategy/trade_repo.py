# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List
from sqlalchemy import select
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyPositionItem
from alpha_chain_x.models.sql_models.strategy_instance import StrategyInstance
from alpha_chain_x.models.sql_models.strategy_trade import StrategyTrade


class StrategyTradeRepo:
    orm_table = StrategyTrade
    out_dto = StrategyPositionItem


    @classmethod
    async def list_by_strategy_id(cls, strategy_id: str, login_user_id: int) -> List[StrategyPositionItem]:
        """
        根据策略ID查询成交记录，强制校验策略归属当前登录用户，防止越权
        :param strategy_id: 前端传入待查询策略ID
        :param login_user_id: jwt解析的当前登录用户ID
        """
        async with get_async_session() as session:
            stmt = (
                select(StrategyTrade)
                .join(StrategyInstance, StrategyTrade.strategy_id == StrategyInstance.strategy_id)
                .where(
                    StrategyTrade.strategy_id == strategy_id,
                    StrategyInstance.user_id == login_user_id,
                    StrategyInstance.deleted == False
                )
            )
            res = await session.execute(stmt)
            records = res.scalars().all()
            return [cls.out_dto.model_validate(row) for row in records]