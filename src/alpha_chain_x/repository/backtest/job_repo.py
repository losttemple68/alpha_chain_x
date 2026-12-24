# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Optional
from alpha_chain_x.db.redis.redis_cache import get_progress_from_redis
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session

from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestJobParams
from alpha_chain_x.models.sql_models.backtest_job import BacktestJob
from alpha_chain_x.infrastructure.logging.logger_factory import bt_logger


class BacktestJobRepo:
    orm_table = BacktestJob
    out_dto = BacktestJobParams

    @classmethod
    async def list_by_user_api(cls, user_id: int, api_id: int) -> List[BacktestJobParams]:
        """根据用户ID+API ID 查询可见状态的回测任务列表，返回独立业务实体（无Session依赖）"""
        async with get_async_session() as session:
            try:
                orm_list: List[BacktestJob] = await async_find_by_fields(
                    model_class=cls.orm_table,
                    return_list=True,
                    session=session,
                    api_id=api_id,
                    user_id=user_id,
                    job_status__in=BacktestStatus.visible_statuses(),
                )
                dto_list = [BacktestJobParams.model_validate(item) for item in orm_list]
                for dto in dto_list:
                    dto.progress = await get_progress_from_redis(dto.task_id) 
                return dto_list
            except Exception as e:
                bt_logger.exception(str(e))
                return []

    @classmethod
    async def update_status(
        cls,
        task_id: int,
        user_id: int,
        job_status: BacktestStatus,
    ) -> bool:
        """根据 task_id + user_id 修改回测任务状态，返回是否成功"""
        bt_logger.warning(f"1---task_id: {task_id},user_id:{user_id} not found")
        async with get_async_session() as session:
            try:
                task: Optional[BacktestJob] = await async_find_by_fields(
                    model_class=cls.orm_table,
                    return_list=False,
                    session=session,
                    task_id=task_id,
                    user_id=user_id,
                )
                if not task:
                    bt_logger.warning(f"task_id: {task_id},user_id:{user_id} not found")
                    return False

                task.job_status = job_status.value
                return True
            except Exception as e:
                bt_logger.exception(str(e))
                return False