# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns


async def get_progress_from_redis(task_id: str) -> float:
    try:
        redis = await get_redis_client()
        key = RedisKeyPatterns.BACKTEST["PROGRESS"].format(task_id=task_id)
        value = await redis.get(key)
        if value is None:
            return 0.0
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        return float(value)
    except Exception as e:
        logger.warning(f"读取回测进度失败, task_id={task_id}, err={e}")
        return 0.0