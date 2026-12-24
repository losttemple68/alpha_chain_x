# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List
from sqlalchemy import func, select
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.common import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, DelFlag
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.models.pydantic_models.response.strategy.history_response import StrategyHistoryListResp
from alpha_chain_x.models.sql_models.strategy_instance import StrategyInstance
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class StrategyHistoryRepo:
    orm_table = StrategyInstance
    out_dto = StrategyRunningParams

    @classmethod
    async def get_history_list(
        cls,
        api_id: int,
        user_id: int,
        page: int = DEFAULT_PAGE,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> StrategyHistoryListResp:
        page_size = min(page_size, MAX_PAGE_SIZE)
        offset = (page - 1) * page_size
        logger.info(f"api_id:{api_id}, user_id:{user_id} page: {page}, page_size: {page_size}, offset: {offset}")
        async with get_async_session() as session:
            where_clause = (
                cls.orm_table.api_id == api_id,
                cls.orm_table.user_id == user_id,
                cls.orm_table.del_flag == DelFlag.NORMAL.value,
                cls.orm_table.status.in_(StrategyInstanceStatus.history_status_list()),
            )

            # 统计总数
            count_stmt = select(func.count(cls.orm_table.id)).where(*where_clause)
            total = await session.scalar(count_stmt) or 0

            # 分页数据
            stmt = (
                select(cls.orm_table)
                .where(*where_clause)
                .order_by(cls.orm_table.created_at.desc())
                .limit(page_size)
                .offset(offset)
            )
            res = await session.execute(stmt)
            orm_records = res.scalars().all()
            logger.info(f"orm_records: {orm_records}")

            instance_list: List[StrategyRunningParams] = [
                cls.out_dto.model_validate(rec) for rec in orm_records
            ]

        return StrategyHistoryListResp(
            total=total,
            instance_list=instance_list,
            page=page,
            page_size=page_size
        )