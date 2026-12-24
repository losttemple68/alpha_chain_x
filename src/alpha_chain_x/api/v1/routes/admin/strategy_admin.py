# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Dict, List
from fastapi import APIRouter, Depends
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.models.pydantic_models.request.admin.strategy_admin_request import ExchangeOrderHistoryRequest
from alpha_chain_x.services.admin.strategy_ops_service import StrategyOpsService
from alpha_chain_x.utils.auth.dependencies import get_admin_user_id


router = APIRouter(tags=["后台策略管理"])


@router.get(
    path="/strategy/{strategy_id}/debug-snapshot",
    summary="获取策略调试快照",
    description="【内部维护接口】导出策略当前完整运行状态快照，用于后台排查问题，不对外暴露",
    response_model=APIResponse[dict]
)
@api_handler
async def get_strategy_debug_snapshot(
    strategy_id: str,
    user_id: int = Depends(get_admin_user_id)
) -> APIResponse[dict]:
    service = StrategyOpsService()
    snapshot_data = await service.get_strategy_debug_snapshot(strategy_id, user_id)
    return APIResponse.success(data=snapshot_data)


@router.post(
    path="/strategy/{strategy_id}/debug-print",
    summary="设置策略调试打印开关",
    description="【内部维护接口】远程开启/关闭策略实例调试打印日志，无需重启策略，管理员专用接口",
    response_model=APIResponse[None]
)
@api_handler
async def set_strategy_debug_print(
    strategy_id: str,
    enable: bool,
    user_id: int = Depends(get_admin_user_id)
) -> APIResponse[None]:
    service = StrategyOpsService()
    await service.set_strategy_debug_print(strategy_id, enable, user_id)
    return APIResponse.success() 


@router.get(
    path="/exchange/order-history",
    summary="查询交易所历史订单",
    description="【管理员接口】直接查询交易所账户历史订单，可指定时间范围与分页",
    response_model=APIResponse[List[Dict]]
)
@api_handler
async def get_exchange_order_history(
    query: ExchangeOrderHistoryRequest = Depends(),
    user_id: int = Depends(get_admin_user_id)
) -> APIResponse[List[Dict]]:
    service = StrategyOpsService()
    data = await service.get_exchange_order_history(query)
    return APIResponse.success(data=data)