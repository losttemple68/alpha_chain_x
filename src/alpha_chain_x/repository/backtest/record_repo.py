# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional

from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import EquityCurve
from alpha_chain_x.models.pydantic_models.response.backtest_response import BacktestResultResponse
from alpha_chain_x.models.sql_models.backtest_result_record import BacktestRecord
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.serializers import serialize_to_json

DEFAULT_SAMPLED_POINTS = 3000

class BackTestRecordRepo:
    orm_table = BacktestRecord
    out_dto = BacktestResultResponse

    @classmethod
    async def get_by_task_id(cls, task_id: str, user_id: int) -> Optional[BacktestResultResponse]:
        """根据 task_id 查询回测结果，返回独立业务实体（无 Session 依赖）"""
        async with get_async_session() as session:
            try:
                orm_obj: Optional[BacktestRecord] = await async_find_by_fields(
                    model_class=cls.orm_table,
                    session=session,
                    task_id=task_id,
                    user_id=user_id,
                )
                if not orm_obj:
                    logger.debug(f"get_by_task_id: no record found, task_id={task_id}")
                    return None

                return cls._to_dto(orm_obj)
            except Exception as e:
                logger.exception(f"get_by_task_id error, task_id={task_id}: {str(e)}")
                return None

    @classmethod
    def _to_dto(cls, orm_obj: BacktestRecord) -> BacktestResultResponse:
        """ORM 对象 -> 业务 DTO，处理 equity_curve JSON 反序列化"""
        equity_curve_raw = orm_obj.equity_curve
        equity_curve: Optional[EquityCurve] = None
        try:
            if isinstance(equity_curve_raw, dict):
                equity_curve = EquityCurve.model_validate(equity_curve_raw)
            else:
                logger.warning(
                    f"_to_dto: equity_curve_raw is not dict, type={type(equity_curve_raw)}"
                )
        except Exception as e:
            logger.exception(f"_to_dto model_validate failed: {str(e)}")
            equity_curve = None

        return BacktestResultResponse(
            task_id=orm_obj.task_id,
            equity_curve=equity_curve,
        )

    @classmethod
    async def save_equity_curve(
        cls,
        task_id: str,
        user_id: int,
        equity_curve,
    ) -> bool:
        """保存回测净值曲线到 backtest_record 表"""
        try:
            equity_curve_data = serialize_to_json(equity_curve)
            async with get_async_session() as session:
                record = BacktestRecord(
                    task_id=task_id,
                    user_id=user_id,
                    equity_curve=equity_curve_data,
                )
                session.add(record)
                return True
        except Exception as e:
            logger.exception(f"save_equity_curve error, task_id={task_id}: {str(e)}")
            return False
