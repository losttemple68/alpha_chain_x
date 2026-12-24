# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.common import DelFlag
from alpha_chain_x.models.sql_models.strategy_config import StrategyConfig
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class StrategyConfigRepo:

    @classmethod
    async def create(cls, session, strategy_config: StrategyConfig) -> str:
        """新增策略配置，flush后返回config_id"""
        session.add(strategy_config)
        await session.flush()
        return strategy_config.config_id

    @classmethod
    async def delete_strategy_config(cls, config_id: str, user_id: int) -> bool:
        async with get_async_session() as session:
            strategy_config = await async_find_by_fields(
                model_class=StrategyConfig,
                session=session,
                config_id=config_id,
                user_id=user_id,
            )

            if not strategy_config:
                logger.error(f"config_id:{config_id} user_id:{user_id} not exist")
                raise Exception(MessageKeys.Strategy.STRATEGY_CONFIG_DELETE_NOT_EXIST)

            strategy_config.del_flag = DelFlag.DELETED.value
            session.add(strategy_config)

        return True

    @classmethod
    async def list_by_user_and_api_id(
        cls,
        session,
        user_id: int,
        api_id: int
    ) -> list[StrategyConfig]:
        """根据用户id、api_id 查询策略配置列表（自动过滤已软删数据）"""
        return await async_find_by_fields(
            model_class=StrategyConfig,
            session=session,
            user_id=user_id,
            api_id=api_id,
            del_flag=DelFlag.NORMAL.value,
            return_list=True
        )

    @classmethod
    async def get_raw_by_config_id(
        cls,
        session,
        config_id: str,
        user_id: int,
    ) -> Optional[StrategyConfig]:
        query_params = {
            "config_id": config_id,
            "user_id": user_id,
            "del_flag": DelFlag.NORMAL.value,
        }
        return await async_find_by_fields(
            model_class=StrategyConfig,
            session=session,
            **query_params
        )

    @classmethod
    async def update(cls, session, strategy_config: StrategyConfig) -> str:
        """更新策略配置"""
        session.add(strategy_config)
        await session.flush()
        return strategy_config.config_id
