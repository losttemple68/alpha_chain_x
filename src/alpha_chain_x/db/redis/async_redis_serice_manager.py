# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import os
import asyncio
import time
import redis.asyncio as redis
from redis.exceptions import ConnectionError, TimeoutError
from typing import Optional

from alpha_chain_x.models.enums.common import RedisDB
from .redis_base_manager import RedisBaseManager
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.config.settings import settings


class AsyncRedisServiceManager(RedisBaseManager):
    """
    异步版 Redis 基础管理器
    职责：维护多 db 异步连接池、连接探活、获取 redis 客户端
    """
    _lock = asyncio.Lock()
    _pool_lock = asyncio.Lock()
    _connection_pools: dict[int, redis.Redis] = {}

    def __init__(self, db: int = RedisDB.MAIN):
        super().__init__(db=db)
        self._redis_client: Optional[redis.Redis] = None

    @classmethod
    async def get_instance(cls, db: int = RedisDB.MAIN) -> "AsyncRedisServiceManager":
        """异步单例获取"""
        if db not in cls._instances:
            async with cls._lock:
                if db not in cls._instances:
                    instance = cls(db=db)
                    cls._instances[db] = instance
        return cls._instances[db]

    async def _init_client(self) -> None:
        """初始化异步 Redis 客户端"""
        if self.db in self._connection_pools:
            return

        async with self._pool_lock:
            if self.db in self._connection_pools:
                return

            if settings.REDIS_PASSWORD:
                redis_url = (
                    f"redis://:{settings.REDIS_PASSWORD}@{settings.REDIS_HOST}:"
                    f"{settings.REDIS_INTERNAL_PORT}/{self.db}"
                )
            else:
                redis_url = f"redis://{settings.REDIS_HOST}:{settings.REDIS_INTERNAL_PORT}/{self.db}"

            logger.debug(f"redis_url: {redis_url}")
            self._redis_client = redis.from_url(
                redis_url,
                decode_responses=settings.REDIS_DECODE_RESPONSES,
                socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
                socket_connect_timeout=settings.REDIS_SOCKET_CONNECT_TIMEOUT,
                max_connections=settings.REDIS_MAX_CONNECTIONS,
                retry_on_timeout=settings.REDIS_RETRY_ON_TIMEOUT,
                socket_keepalive_options=settings.REDIS_SOCKET_KEEPALIVE_OPTIONS,
                encoding="utf-8",
            )
            self._connection_pools[self.db] = self._redis_client
            logger.debug(f"Created new async connection for DB {self.db}, pid: {os.getpid()}")

    async def get_redis_client(self) -> redis.Redis:
        """获取异步 Redis 客户端，内置探活与重连"""
        current_time = time.time()
        if self._redis_client is None:
            await self._init_client()

        if current_time - self._last_connection_test > self._connection_test_interval:
            try:
                await self._redis_client.ping()
                self._last_connection_test = current_time
            except (ConnectionError, TimeoutError) as e:
                logger.warning(
                    f"Redis connection error (async) for DB {self.db}, reinitializing: {str(e)}"
                )
                self._connection_pools.pop(self.db, None)
                self._redis_client = None
                await self._init_client()
                try:
                    await self._redis_client.ping()
                    self._last_connection_test = current_time
                except Exception as re:
                    logger.error(f"Failed to reconnect to Redis DB {self.db} (async): {str(re)}")
                    raise re

        if not self._redis_client:
            raise RuntimeError("Redis client is not initialized")

        return self._redis_client

    async def get_pubsub(self):
        """获取 Redis pubsub 实例"""
        client = await self.get_redis_client()
        return client.pubsub()


async def get_redis_client(db: int = RedisDB.MAIN) -> redis.Redis:
    """顶层入口：获取 Redis 客户端实例"""
    redis_manager = await AsyncRedisServiceManager.get_instance(db)
    return await redis_manager.get_redis_client()
