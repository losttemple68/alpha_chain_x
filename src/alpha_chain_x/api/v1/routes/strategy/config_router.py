# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.models.pydantic_models.request.strategy.config_request import (
    CreateStrategyConfigRequest,
    CreateStrategyInstanceByConfigRequest,
    UpdateStrategyConfigRequest,
)
from alpha_chain_x.models.pydantic_models.response.strategy.config_response import (
    CreateStrategyConfigResponse,
    CreateStrategyInstanceByConfigResponse,
    StrategyConfigResponse,
    StrategyConfigListPageResponse,
    UpdateStrategyConfigResponse)

from alpha_chain_x.services.strategy.config_service import StrategyConfigService
from alpha_chain_x.utils.auth.dependencies import get_current_user_id
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.infrastructure.logging.logger_factory import logger

router = APIRouter(tags=["策略配置"])


@router.post(
    path="/strategy/create_strategy_config", 
    summary="创建策略配置", 
    description="创建策略配置",
    response_model=APIResponse[CreateStrategyConfigResponse]
)
@api_handler
async def create_strategy_config(
    request: CreateStrategyConfigRequest,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[CreateStrategyConfigResponse]:
    """创建策略配置"""
    server = StrategyConfigService()
    config_id = await server.create_strategy_config(request, user_id)
    if not config_id:
        return APIResponse.error(message_key=MessageKeys.Strategy.STRATEGY_CONFIG_CREATE_FAILED)

    return APIResponse.success(MessageKeys.Strategy.STRATEGY_CONFIG_CREATE_SUCESS, data=CreateStrategyConfigResponse(config_id=config_id))


@router.get( 
    path="/strategy/config/list", 
    summary="获取策略配置列表", 
    description="获取当前用户的所有策略配置列表",
    response_model=APIResponse[StrategyConfigListPageResponse])
@api_handler
async def get_strategy_config_list(
    api_id: int,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyConfigListPageResponse]:
    server = StrategyConfigService()
    config_list = await server.get_strategy_config_list(api_id, user_id)
    
    return APIResponse.success(
        MessageKeys.Strategy.STRATEGY_CONFIG_LIST_GET_SUCCESS,
        data=config_list
    )


@router.get(
    path="/strategy/config", 
    summary="获取策略配置", 
    description="获取策略配置",
    response_model=APIResponse[StrategyConfigResponse]
)
@api_handler
async def get_strategy_config(
    config_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[StrategyConfigResponse]:
    """获取策略配置"""
    server = StrategyConfigService()
    configs = await server.get_strategy_config(config_id, user_id)
    if not configs:
        return APIResponse.error(message_key=MessageKeys.Strategy.STRATEGY_CONFIG_GET_FAILED)

    return APIResponse.success(MessageKeys.Strategy.STRATEGY_CONFIG_GET_SUCCESS, data=configs)


@router.post(
    path="/strategy/instance/create",
    summary="创建策略实例",
    description="通过策略配置，创建一个可运行的策略实例",
    response_model=APIResponse[CreateStrategyInstanceByConfigResponse]
)
@api_handler
async def create_strategy_instance(
    request: CreateStrategyInstanceByConfigRequest,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[CreateStrategyInstanceByConfigResponse]:
    """从策略配置创建运行实例（自动复制参数、资金、交易对等）"""
    service = StrategyConfigService()
    instance = await service.create_strategy_instance(request, user_id)
    return APIResponse.success(message_key=MessageKeys.Strategy.STRATEGY_CREATE_SUCCESS, data=instance)


@router.patch(
    path="/strategy/config/{config_id}/delete",
    summary="删除策略配置",
    description="删除策略配置",
    response_model=APIResponse[None]
)
@api_handler
async def delete_strategy_config(
    config_id: str,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[None]:
    """删除策略配置"""
    server = StrategyConfigService()
    if not await server.delete_strategy_config(config_id, user_id):
        return APIResponse.error(message_key=MessageKeys.Strategy.STRATEGY_CONFIG_DELETE_FAILED)
    
    return APIResponse.success(MessageKeys.Strategy.STRATEGY_CONFIG_DELETE_SUCCESS)


@router.put(
    path="/strategy/update_strategy_config",
    summary="修改策略配置",
    description="更新已存在的策略配置参数",
    response_model=APIResponse[UpdateStrategyConfigResponse]
)
@api_handler
async def update_strategy_config(
    request: UpdateStrategyConfigRequest,
    user_id: int = Depends(get_current_user_id)
) -> APIResponse[UpdateStrategyConfigResponse]:
    """修改策略配置"""
    server = StrategyConfigService()
    config_id = await server.update_strategy_config(request, user_id)
    if not config_id:
        return APIResponse.error(message_key=MessageKeys.Strategy.STRATEGY_CONFIG_UPDATE_FAILED)

    return APIResponse.success(
        MessageKeys.Strategy.STRATEGY_CONFIG_UPDATE_SUCESS,
        data=UpdateStrategyConfigResponse(config_id=config_id)
    )