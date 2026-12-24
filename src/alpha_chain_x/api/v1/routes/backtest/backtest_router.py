# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.models.pydantic_models.request.strategy.backtest_request import BacktestTaskCreateRequest
from alpha_chain_x.models.pydantic_models.response.backtest_response import BacktestJobListResponse, BacktestResultResponse, BacktestTimeRangeResponse
from alpha_chain_x.utils.auth.dependencies import get_current_user_id
from alpha_chain_x.services.strategy.backtest_service import BacktestService
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.infrastructure.logging.logger_factory import logger

router = APIRouter(tags=["回测"])

@router.get(
    path="/backtest/supported-time-range",
    summary="获取回测支持的时间范围",
    description="获取回测支持的全局时间范围，以及指定标的各自的时间范围",
    response_model=APIResponse[BacktestTimeRangeResponse]
)
@api_handler
async def get_backtest_supported_time_range(
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[BacktestTimeRangeResponse]:
    """获取回测支持的时间范围"""
    server = BacktestService()
    time_range = await server.get_supported_time_range()
    if not time_range:
        return APIResponse.error(message_key=MessageKeys.Strategy.BACKTEST_TIME_RANGE_GET_FAILED)

    return APIResponse.success(
        message_key=MessageKeys.Strategy.BACKTEST_TIME_RANGE_GET_SUCCESS,
        data=time_range
    )

@router.post(
    path="/backtest/tasks", 
    summary="创建回测任务", 
    description="创建回测任务",
    response_model=APIResponse[str]
)
@api_handler
async def create_backtest_task(
    request: BacktestTaskCreateRequest,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[str]:
    """创建回测任务"""
    server = BacktestService()
    task_id = await server.add_backtest_task(request, user_id)
    if not task_id:
        return APIResponse.error(message_key=MessageKeys.Strategy.BACKTEST_CREATE_FAILED)
    
    logger.info(f"创建回测任务成功，任务ID：{task_id}")
    return APIResponse.success(message_key=MessageKeys.Strategy.BACKTEST_CREATE_SUCCESS, data=task_id)


@router.get(
    path="/backtest/tasks/list", 
    summary="获取回测任务列表", 
    description="获取回测任务列表",
    response_model=APIResponse[BacktestJobListResponse]
)
@api_handler
async def get_backtest_task_list(
    api_id: int,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[BacktestJobListResponse]:
    """获取回测任务列表"""
    server = BacktestService()
    result = await server.get_backtest_task_list(api_id, user_id)
    return APIResponse.success(message_key=MessageKeys.Strategy.BACKTEST_GET_LIST_SUCCESS, data=result)


@router.patch(
    path="/backtest/tasks/{task_id}", 
    summary="删除回测任务", 
    description="删除回测任务",
    response_model=APIResponse[None]
)
@api_handler
async def delete_backtest_task(
    task_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[None]:
    """删除回测任务"""
    server = BacktestService()
    result = await server.delete_backtest_task(task_id, user_id)
    if not result:
        return APIResponse.error(message_key=MessageKeys.Strategy.BACKTEST_DELETE_FAILED)
    
    return APIResponse.success(message_key=MessageKeys.Strategy.BACKTEST_DELETE_SUCCESS)

@router.get(
    path="/backtest/tasks/{task_id}/result",
    summary="获取回测结果",
    description="获取回测任务的回测结果",
    response_model=APIResponse[BacktestResultResponse]
)
@api_handler
async def get_backtest_result(
    task_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[BacktestResultResponse]:
    """获取回测结果"""
    server = BacktestService()
    result = await server.get_backtest_result(task_id, user_id)
    if not result:
        return APIResponse.error(message_key=MessageKeys.Strategy.BACKTEST_RESULT_GET_FAILED)

    return APIResponse.success(
        data=result,
        message_key=MessageKeys.Strategy.BACKTEST_RESULT_GET_SUCCESS
    )