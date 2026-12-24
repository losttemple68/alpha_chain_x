# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Optional
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.common import DelFlag
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.models.sql_models.strategy_instance import StrategyInstance


class StrategyInstanceRepo:
    orm_table = StrategyInstance
    out_dto = StrategyRunningParams

    @classmethod
    async def list_by_user_api(cls, user_id: int, api_id: int) -> List[StrategyRunningParams]:
        """根据用户ID+API ID 查询全部未删除策略实例，返回独立业务实体（无Session依赖）"""
        async with get_async_session() as session:
            # 查询数据库ORM记录
            orm_record_list: List[StrategyRunningParams] = await async_find_by_fields(
                model_class=cls.orm_table,
                return_list=True,
                session=session,
                to_model=cls.out_dto,
                api_id=api_id,
                user_id=user_id,
                del_flag=DelFlag.NORMAL.value,
                status__in=StrategyInstanceStatus.alive_status_list()
            )

            return orm_record_list

    @classmethod
    async def get_raw_by_config_id(cls, user_id: int, config_id: str, session) -> StrategyInstance:
        instance = await async_find_by_fields(
            model_class=cls.orm_table,
            session=session,
            user_id=user_id,
            config_id=config_id,
            del_flag=DelFlag.NORMAL.value
        )

        return instance

    @classmethod
    async def list_running(cls):
        async with get_async_session() as session:
            instances = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                del_flag=DelFlag.NORMAL.value,
                status__in=StrategyInstanceStatus.alive_status_list(),
                return_list=True
            )

            return instances

    @classmethod
    async def get_strategy_by_market_and_side(
        cls,
        api_id: int,
        exchange: str,
        symbol: str,
        position_side: str,
        product_type: str
    ) -> Optional[StrategyInstance]:
        async with get_async_session() as session:
            instance = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                api_id=api_id,
                exchange=exchange,
                symbol=symbol,
                status__in=StrategyInstanceStatus.alive_status_list(),
                position_side__in=[position_side, PositionSide.BOTH.value],
                product_type = product_type,
                del_flag=DelFlag.NORMAL.value
            )
            return instance

    @classmethod
    async def save_status_to_db(cls, strategy_id: int, status: StrategyInstanceStatus)->bool:
        async with get_async_session() as session:
            instance = await async_find_by_fields(
                model_class=cls.orm_table,
                session=session,
                strategy_id=strategy_id,
            )
            if not instance:
                return False

            instance.status = status.value

        return True