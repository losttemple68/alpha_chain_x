# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends, Query
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.models.enums.common import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from alpha_chain_x.models.pydantic_models.response.strategy.history_response import StrategyHistoryListResp
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyPositionListResp
from alpha_chain_x.services.strategy.history_service import StrategyHistoryService
from alpha_chain_x.utils.auth.dependencies import get_current_user_id


router = APIRouter(tags=["历史策略"])


@router.get(
    path="/history/list", 
    summary="获取策略配置", 
    description="获取策略配置",
    response_model=APIResponse[StrategyHistoryListResp]
)
@api_handler
async def query_strategy_history_list(
    api_id: int,
    user_id: int = Depends(get_current_user_id),
    page: int = Query(DEFAULT_PAGE, ge=1, description="页码，从1开始"),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="每页条数"),
) -> APIResponse[StrategyHistoryListResp]:
    service = StrategyHistoryService()
    data = await service.list_user_strategy_history(api_id, user_id, page, page_size)
    return APIResponse.success(MessageKeys.StrategyHistory.STRATEGY_HISTORY_LIST_GET_SUCCESS, data)


@router.get(
    path="/history/position-overview", 
    summary="获取策略配置详情", 
    description="获取策略配置详情",
    response_model=APIResponse[StrategyPositionListResp]
)
@api_handler
async def query_strategy_history_position_overview(
    strategy_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyPositionListResp]:
    service = StrategyHistoryService()
    data = await service.build_strategy_history_position_overview(strategy_id, user_id)
    return APIResponse.success(MessageKeys.StrategyHistory.POSITION_OVERVIEW_GET_SUCCESS, data)