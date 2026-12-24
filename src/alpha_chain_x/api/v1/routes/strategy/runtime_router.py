# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends, Query
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.models.enums.common import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyOperateRequest
from alpha_chain_x.models.pydantic_models.request.strategy.order_snap_request import OrderSnap
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import (
    StrategyInstanceListResp,
    StrategyPositionListResp, 
    StrategyRiskResp
)
from alpha_chain_x.models.pydantic_models.response.strategy.log_response import StrategyLogListResp
from alpha_chain_x.models.pydantic_models.response.strategy.order_snap_response import OrderSnapItem
from alpha_chain_x.services.strategy.runtime_service import StrategyRuntimeService
from alpha_chain_x.utils.auth.dependencies import get_current_user_id
from alpha_chain_x.infrastructure.logging.logger_factory import logger

router = APIRouter(tags=["运行中的策略"])

@router.post(
    path="/strategy/instance/operate",
    summary="策略运行时操作",
    description="支持:START=启动, PAUSE=暂停, STOP=关停/遗留",
    response_model=APIResponse[None]
)
@api_handler
async def strategy_runtime_operate(
    request: StrategyOperateRequest,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[None]:
    service = StrategyRuntimeService()
    await service.operate(request, user_id)
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_OPERATE_SUCCESS)


@router.get(
    path="/strategy/instance/list",
    summary="获取策略运行列表",
    description="获取策略运行列表",
    response_model=APIResponse[StrategyInstanceListResp]
)
@api_handler
async def get_strategy_running_list(
    api_id: int,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyInstanceListResp]:
    service = StrategyRuntimeService()
    detail = await service.get_strategy_running_list(api_id, user_id)
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_LIST_GET_SUCCESS, data=detail)


@router.get(
    path="/strategy/position/list",
    summary="策略持仓列表",
    description="查询指定策略全部持仓信息",
    response_model=APIResponse[StrategyPositionListResp]
)
@api_handler
async def get_strategy_running_position(
    strategy_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyPositionListResp]:
    service = StrategyRuntimeService()
    detail = await service.get_strategy_position_overview(strategy_id, user_id)
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_POSITION_LIST_GET_SUCCESS, data=detail)


@router.get(
    path="/strategy/instance/risk",
    summary="获取策略持仓风险数据",
    description="校验用户权限，查询当前策略持仓风险指标，仅可查询本人创建策略",
    response_model=APIResponse[StrategyRiskResp]
)
@api_handler
async def get_strategy_risk_overview(
    strategy_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyRiskResp]:
    service = StrategyRuntimeService()
    risk_data = await service.get_strategy_risk_overview(strategy_id, user_id)
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_RISK_GET_SUCCESS, data=risk_data)


@router.get(
    path="/strategy/order-snap",
    summary="获取策略订单快照",
    description="获取策略订单快照",
    response_model=APIResponse[OrderSnapItem]
)
@api_handler
async def get_order_snap(
    client_order_id: str = Query(...),
    operate_type: str = Query(...),
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[OrderSnapItem]:
    order_snap = OrderSnap(client_order_id=client_order_id, operate_type=operate_type)
    service = StrategyRuntimeService()
    detail = await service.get_order_snap(order_snap, user_id)
    logger.info(f"获取策略订单快照: {order_snap}, detail: {detail}, type: {type(detail)}")
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_ORDER_SNAP_GET_SUCCESS, data=detail)


@router.get(
    path="/strategy/logs",
    summary="获取策略运行日志",
    description="分页获取指定策略实例的运行日志，按时间倒序",
    response_model=APIResponse[StrategyLogListResp]
)
@api_handler
async def list_strategy_logs(
    strategy_id: str = Query(..., description="策略运行实例ID"),
    page: int = Query(DEFAULT_PAGE, ge=1, description="页码，从1开始"),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="每页条数"),
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyLogListResp]:
    service = StrategyRuntimeService()
    detail = await service.list_strategy_logs(
        strategy_id=strategy_id,
        user_id=user_id,
        page=page,
        page_size=page_size
    )
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_LOG_GET_SUCCESS, data=detail)