# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
from typing import Optional

from alpha_chain_x.models.pydantic_models.request.strategy.config_request import (
    CreateStrategyConfigRequest,
    CreateStrategyInstanceByConfigRequest,
    UpdateStrategyConfigRequest,
)
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyInstanceParams
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.response.strategy.config_response import (
    CreateStrategyInstanceByConfigResponse,
    StrategyConfigListPageResponse,
    StrategyConfigListResponse,
    StrategyConfigResponse,
)
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.models.sql_models.strategy_instance import StrategyInstance
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.repository.account.user_api_keys_repo import UserApiKeysRepo
from alpha_chain_x.repository.strategy.config_repo import StrategyConfigRepo
from alpha_chain_x.repository.strategy.instance_repo import StrategyInstanceRepo
from alpha_chain_x.services.strategy.manager.engine import get_strategy_engine
from alpha_chain_x.utils.strategy.instance_builder import (
    build_strategy_config_instance,
    build_strategy_instance,
)


class StrategyConfigService:
    async def create_strategy_config(
        self,
        request: CreateStrategyConfigRequest,
        user_id: int,
    ) -> Optional[str]:
        """创建策略配置"""
        try:
            async with get_async_session() as session:
                user_api_keys = await UserApiKeysRepo.get_raw_by_api_id(
                    api_id=request.api_id,
                    user_id=user_id,
                    session=session,
                )
                if not user_api_keys:
                    logger.error(f"用户 {user_id} 的 API 信息不存在, api_id={request.api_id}")
                    raise Exception(MessageKeys.Account.API_KEY_NOT_EXIST)

                strategy_config = build_strategy_config_instance(request, user_id, user_api_keys.exchange)
                config_id = await StrategyConfigRepo.create(session, strategy_config)

                return config_id
        except Exception as e:
            logger.exception(str(e))
            raise

    async def get_strategy_config_list(
        self,
        api_id: int,
        user_id: int,
    ) -> StrategyConfigListPageResponse:
        async with get_async_session() as session:
            config_list = await StrategyConfigRepo.list_by_user_and_api_id(
                session=session,
                user_id=user_id,
                api_id=api_id,
            )

            items = [
                StrategyConfigListResponse.model_validate(item)
                for item in config_list
            ]
            return StrategyConfigListPageResponse(items=items)

    async def get_strategy_config(
        self,
        config_id: str,
        user_id: int,
    ) -> Optional[StrategyConfigResponse]:
        try:
            async with get_async_session() as session:
                strategy_config = await StrategyConfigRepo.get_raw_by_config_id(
                    session=session,
                    config_id=config_id,
                    user_id=user_id,
                )

                if not strategy_config:
                    return None

                if isinstance(strategy_config.params, str):
                    try:
                        strategy_config.params = json.loads(strategy_config.params)
                    except json.JSONDecodeError:
                        strategy_config.params = {}

                return StrategyConfigResponse.model_validate(strategy_config)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def create_strategy_instance(
        self,
        request: CreateStrategyInstanceByConfigRequest,
        user_id: int,
    ) -> CreateStrategyInstanceByConfigResponse:
        try:
            async with get_async_session() as session:
                logger.info(f"创建策略实例, config_id={request.config_id}")
                strategy_config = await StrategyConfigRepo.get_raw_by_config_id(
                    session=session,
                    config_id=request.config_id,
                    user_id=user_id,
                )
                if not strategy_config:
                    raise Exception(MessageKeys.Strategy.STRATEGY_CONFIG_NOT_EXIST)

                config: StrategyInstanceParams = strategy_config.to_strategy_instance_params()
                strategy_id = await self._start_strategy_instance(config, request, session)
                if not strategy_id:
                    raise Exception(MessageKeys.Strategy.STRATEGY_INSTANCE_START_FAILED)

                return CreateStrategyInstanceByConfigResponse(strategy_id=strategy_id)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def delete_strategy_config(
        self,
        config_id: str,
        user_id: int,
    ) -> bool:
        try:
            return await StrategyConfigRepo.delete_strategy_config(config_id, user_id)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def _start_strategy_instance(
        self,
        config: StrategyInstanceParams,
        request: CreateStrategyInstanceByConfigRequest,
        session,
    ) -> Optional[str]:
        try:
            # 1. 查询 API 信息
            api_info = await UserApiKeysRepo.get_raw_by_api_id(
                api_id=config.api_id,
                user_id=config.user_id,
                session=session,
            )
            if not api_info:
                raise Exception(MessageKeys.Account.API_KEY_NOT_EXIST)

            # 2. 检查是否已经有同方向的策略实例
            has_instance = await StrategyInstanceRepo.get_strategy_by_market_and_side(
                config.api_id,
                config.exchange,
                config.symbol,
                config.position_side,
                config.product_type,
            )
            if has_instance:
                logger.warning(
                    f"已经有同方向的策略实例正在运行, market={config.exchange}, "
                    f"symbol={config.symbol}, side={config.position_side}"
                )
                raise Exception(MessageKeys.Strategy.ERROR_ALREADY_SAME_SIDE_STRATEGY_RUNNING)

            # 3. 构建基础参数
            strategy_instance: StrategyInstance = build_strategy_instance(config, request)
            running_params = strategy_instance.to_strategy_running_params()
            # 4. 传给引擎
            api_key_model = UserApiKeyDTO.model_validate(api_info)
            engine = await get_strategy_engine()
            success = await engine.start_strategy_instance(running_params, api_key_model)
            logger.info(f"启动策略实例成功, success={success}")

            if success:
                strategy_instance.status = StrategyInstanceStatus.RUNNING
                session.add(strategy_instance)
                return running_params.strategy_id
            else:
                raise Exception(MessageKeys.Strategy.START_STRATEGY_INSTANCE_ERROR)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def update_strategy_config(
        self,
        request: UpdateStrategyConfigRequest,
        user_id: int,
    ) -> Optional[str]:
        """更新策略配置"""
        try:
            async with get_async_session() as session:
                # 1. 查询策略配置并且校验归属权
                strategy_config = await StrategyConfigRepo.get_raw_by_config_id(
                    session,
                    request.config_id,
                    user_id=user_id,
                )
                if not strategy_config:
                    logger.error(
                        f"策略配置不存在, config_id={request.config_id}, user_id={user_id}"
                    )
                    raise Exception(MessageKeys.Strategy.STRATEGY_CONFIG_NOT_EXIST)

                # 2. 如果更新了 api_id，则校验新的 api_key 是否归属该用户
                if request.api_id is not None:
                    user_api_keys = await UserApiKeysRepo.get_raw_by_api_id(
                        api_id=request.api_id,
                        user_id=user_id,
                        session=session,
                    )
                    if not user_api_keys:
                        logger.error(f"用户 {user_id} 的 API 信息不存在, api_id={request.api_id}")
                        raise Exception(MessageKeys.Account.API_KEY_NOT_EXIST)

                # 3. 字段映射
                update_data = request.model_dump(exclude_unset=True)
                update_data.pop("config_id", None)

                for field_name, val in update_data.items():
                    setattr(strategy_config, field_name, val)

                config_id = await StrategyConfigRepo.update(session, strategy_config)
                return config_id
        except Exception as e:
            logger.exception(str(e))
            raise
