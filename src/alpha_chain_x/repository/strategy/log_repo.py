# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional

from sqlalchemy import func, select

from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.common import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, LogLevel
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.models.enums.strategy_enums import StrategyLogType
from alpha_chain_x.models.pydantic_models.response.strategy.log_response import StrategyLogDTO, StrategyLogListResp
from alpha_chain_x.models.sql_models.strategy_log import StrategyLog
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class StrategyLogRepo:

    orm_table = StrategyLog
    out_dto = StrategyLogDTO

    @classmethod
    async def write(
        cls,
        *,
        user_id: int,
        api_id: int,
        strategy_id: str,
        log_type: StrategyLogType,
        log_level: LogLevel,
        symbol: str,
        product_type: ProductType,
        instance_status: StrategyInstanceStatus,
        title: str,
        message: str,
        extra: Optional[dict] = None,
    ) -> None:
        try:
            async with get_async_session() as session:
                log_record = StrategyLog(
                    user_id=user_id,
                    api_id=api_id,
                    strategy_id=strategy_id,
                    log_type=log_type.value,
                    log_level=log_level.value,
                    symbol=symbol,
                    product_type=product_type.value,
                    instance_status=instance_status,
                    title=title,
                    message=message,
                    extra=extra,
                )
                session.add(log_record)
        except Exception as e:
            logger.exception(f"[StrategyLog] 写入失败: {e}")

    @classmethod
    async def list_by_strategy(
        cls,
        *,
        user_id: int,
        strategy_id: str,
        page: int = DEFAULT_PAGE,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> StrategyLogListResp:
        """按用户 + 策略实例ID分页查询日志，按创建时间倒序"""
        conditions = [
            cls.orm_table.user_id == user_id,
            cls.orm_table.strategy_id == strategy_id,
        ]

        async with get_async_session() as session:
            # 总数
            total_stmt = (
                select(func.count())
                .select_from(cls.orm_table)
                .where(*conditions)
            )
            total = (await session.execute(total_stmt)).scalar_one()

            # 列表
            stmt = (
                select(cls.orm_table)
                .where(*conditions)
                .order_by(cls.orm_table.created_at.desc(), cls.orm_table.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            rows = (await session.execute(stmt)).scalars().all()

        return StrategyLogListResp(
            total=total,
            items=[cls.out_dto.model_validate(r) for r in rows],
        )