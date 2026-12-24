# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.models.pydantic_models.response.profit_resp import StrategyProfitDailyListResp, StrategyProfitSummaryResp
from alpha_chain_x.services.profit.strategy_profit_service import StrategyProfitService
from alpha_chain_x.utils.auth.dependencies import get_current_user_id


router = APIRouter(tags=["收益统计"])


@router.get(
    path="/strategy/profit-statistics",
    summary="策略盈亏",
    description="策略盈亏",
    response_model=APIResponse[StrategyProfitSummaryResp]
)
@api_handler
async def get_strategy_profit_statistics(
    strategy_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyProfitSummaryResp]:
    service = StrategyProfitService()
    detail = await service.get_strategy_profit_statistics(strategy_id, user_id)
    return APIResponse.success(MessageKeys.Profit.STRATEGY_PROFIT_SUMMARY_GET_SUCCESS, data=detail)


@router.get(
    path="/strategy/profit-daily-list",
    summary="策略日盈亏",
    description="策略日盈亏",
    response_model=APIResponse[StrategyProfitDailyListResp]
)
@api_handler
async def get_strategy_profit_daily_list(
    strategy_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyProfitDailyListResp]:
    service = StrategyProfitService()
    detail = await service.get_strategy_profit_daily_list(strategy_id, user_id)
    return APIResponse.success(MessageKeys.Profit.STRATEGY_DAILY_PROFIT_LIST_GET_SUCCESS, data=detail)