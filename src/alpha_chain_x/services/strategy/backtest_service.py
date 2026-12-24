# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
import json
from typing import Dict, List, Optional, Tuple
from sqlalchemy import union_all
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus
from alpha_chain_x.models.enums.common import CacheTTL
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestParams
from alpha_chain_x.models.pydantic_models.request.strategy.backtest_request import BacktestTaskCreateRequest
from alpha_chain_x.models.pydantic_models.response.backtest_response import BacktestJobListResponse, BacktestResultResponse, BacktestTimeRangeResponse, SymbolTimeRange
from alpha_chain_x.models.sql_models.backtest_job import BacktestJob
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.repository.backtest.job_repo import BacktestJobRepo
from alpha_chain_x.repository.backtest.record_repo import BackTestRecordRepo
from alpha_chain_x.repository.market.indicator_history_repo import IndicatorHistoryRepo
from alpha_chain_x.repository.market.kline_history_repo import KlineHistoryRepo
from alpha_chain_x.utils.serializers import serialize_to_json
from alpha_chain_x.utils.strategy.instance_builder import build_backtest_job, build_backtest_params


class BacktestService:
    async def add_backtest_task(self, request: BacktestTaskCreateRequest, user_id: int) -> Optional[str]:
        async with get_async_session() as session:
            try:
                logger.info(f"开始创建回测任务：{request}")
                # 1. 创建回测任务
                backtest_job, backtest_params = self._create_backtest_job(request, user_id)

                # 2. 保存到 db
                session.add(backtest_job)
                await session.flush()

                # 3. 保存 Redis & 推入队列
                await self._save_task_to_redis(backtest_params)

                return backtest_job.task_id
            except Exception as e:
                logger.exception(str(e))
                return None

    async def get_backtest_task_list(self, api_id: int, user_id: int) -> BacktestJobListResponse:
        try:
            tasks: List[BacktestParams] = await BacktestJobRepo.list_by_user_api(
                api_id=api_id, user_id=user_id
            )
            return BacktestJobListResponse(total=len(tasks), items=tasks)
        except Exception as e:
            logger.exception(str(e))
            return BacktestJobListResponse(total=0, items=[])

    async def delete_backtest_task(self, task_id: str, user_id: int) -> bool:
        return await BacktestJobRepo.update_status(
            task_id=task_id, 
            user_id=user_id, 
            job_status=BacktestStatus.DELETED
        )

    async def get_backtest_result(self, task_id: str, user_id: int) -> Optional[BacktestResultResponse]:
        try:
            logger.info(f"获取回测任务结果：{task_id}, {user_id}")
            task: BacktestResultResponse = await BackTestRecordRepo.get_by_task_id(
                task_id=task_id,
                user_id=user_id
            )
            return task
        except Exception as e:
            logger.exception(str(e))
            return None

    def _create_backtest_job(self, request: BacktestTaskCreateRequest, user_id: int):
        try:
            backtest_job: BacktestJob = build_backtest_job(
                request=request,
                user_id=user_id
            )
            logger.info(f"创建回测任务成功：{backtest_job.to_dict()}")
            backtest_params = build_backtest_params(backtest_job, user_id)

            return backtest_job, backtest_params
        except Exception as e:
            logger.exception(str(e))
            raise e

    async def _save_task_to_redis(self, backtest_params: BacktestParams):
        try:
            task_id = backtest_params.task_id
            task_dict = backtest_params.model_dump()
            cleaned_data = serialize_to_json(task_dict)
            json_str = json.dumps(cleaned_data)

            redis_client = await get_redis_client()
            task_key = RedisKeyPatterns.BACKTEST["TASK"].format(task_id=task_id)

            await redis_client.setex(
                task_key,
                CacheTTL.ONE_DAY.value,
                json_str
            )
            await redis_client.lpush(RedisKeyPatterns.BACKTEST_QUEUE, task_id)
        except Exception as e:
            logger.exception(str(e))

    async def get_supported_time_range(self) -> BacktestTimeRangeResponse:
        try:
            async with get_async_session() as session:
                sub_kline = KlineHistoryRepo.get_time_bounds()
                sub_ind = IndicatorHistoryRepo.get_time_bounds()

                stmt = union_all(sub_kline, sub_ind)
                res = await session.execute(stmt)
                rows = res.fetchall()

                kline_map: dict[tuple[str, str], tuple[int, int]] = {}
                ind_map: dict[tuple[str, str], tuple[int, int]] = {}

                for row in rows:
                    key = (row.exchange, row.symbol)
                    if row.source == "kline":
                        kline_map[key] = (row.min_ts, row.max_ts)
                    else:
                        ind_map[key] = (row.min_ts, row.max_ts)

                common_keys = kline_map.keys() & ind_map.keys()
                logger.info(f"common_keys={len(common_keys)}: {list(common_keys)}")

                symbol_ranges: list[SymbolTimeRange] = []
                offset_ms = 3600 * 1000  # 预热偏移 1小时

                for key in common_keys:
                    ex, sym = key
                    k_min, k_max = kline_map[key]
                    i_min, i_max = ind_map[key]
                    
                    # 起始时间取 max(两边最早)，加上预热偏移；结束时间取 min(两边最晚)
                    inter_start_ts = max(k_min, i_min) + offset_ms
                    inter_end_ts = min(k_max, i_max)

                    if inter_start_ts >= inter_end_ts:
                        logger.warning(f"skip {key}: start >= end")
                        continue

                    start_dt = datetime.fromtimestamp(inter_start_ts / 1000)
                    end_dt = datetime.fromtimestamp(inter_end_ts / 1000)

                    symbol_ranges.append(SymbolTimeRange(
                        symbol=sym,
                        exchange=ex,
                        interval="1m",  # 固定给1m（或者你在DTO里设默认值），不再从数据库取
                        start_ts=inter_start_ts,
                        end_ts=inter_end_ts,
                        start_date=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                        end_date=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    ))

                return BacktestTimeRangeResponse(symbol_ranges=symbol_ranges)

        except Exception as e:
            logger.exception(f"get_supported_time_range failed: {e}")
            return BacktestTimeRangeResponse()
