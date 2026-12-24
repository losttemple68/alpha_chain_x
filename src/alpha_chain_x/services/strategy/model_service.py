# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

# 策略模板相关（查模板）
from alpha_chain_x.models import StrategyModel
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.response.strategy.config_response import (
    StrategyModelResponse,
    StrategyModelListResponse)
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.db.database.query.base_query import async_find_by_fields


class StrategyModelService:
    async def get_strategy_model(self)-> StrategyModelListResponse:
        try:
            async with get_async_session() as session:
                strategy_model_list = await async_find_by_fields(
                    model_class=StrategyModel,
                    session=session,
                    return_list=True)

            items = [
                StrategyModelResponse.model_validate(item)
                for item in strategy_model_list
            ]

            # 返回封装好的结构体
            return StrategyModelListResponse(
                items=items
            )

        except Exception as e:
            logger.exception(str(e))
            raise