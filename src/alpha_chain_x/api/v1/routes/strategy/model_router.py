# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.models.pydantic_models.response.strategy.config_response import (
    StrategyModelListResponse,)
from alpha_chain_x.services.strategy.model_service import StrategyModelService
from alpha_chain_x.core.constants import MessageKeys


router = APIRouter(tags=["策略模板"])


@router.get(
    path="/strategy/model", 
    summary="获取策略模版列表", 
    description="获取策略模版列表",
    response_model=APIResponse[StrategyModelListResponse]
)
@api_handler
async def get_strategy_model() -> APIResponse[StrategyModelListResponse]:
    """获取策略模版列表"""
    server = StrategyModelService()
    models = await server.get_strategy_model()
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_MODEL_GET_SUCCESS, data=models)
