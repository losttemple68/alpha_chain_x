# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.pydantic_models.internal.strategy.grid_models import (
    GridRuntimeState,
    RefillRepostTask,
    TpAdjustTask,
)

class GridStateStore:
    KEY_CENTER_PRICE = "GRID_CENTER_PRICE"
    KEY_LAST_REBUILD_TS = "LAST_REBUILD_TS"
    KEY_TP_ADJUST = "BAD_POS_ADJUST_TASKS"
    KEY_REFILL = "REFILL_REPOST_TASKS"

    def __init__(self, redis_client: Any, strategy_id: str, logger: UvicLogger):
        self._redis = redis_client
        self._strategy_id = strategy_id
        self._logger = logger

    def _key(self, name: str) -> str:
        return RedisKeyPatterns.STRATEGY_GRID[name].format(strategy_id=self._strategy_id)

    async def load(self) -> GridRuntimeState:
        """启动时恢复全部网格状态"""
        state = GridRuntimeState()
        if not self._redis:
            self._logger.warning("无 Redis，无法恢复网格状态")
            return state

        try:
            # 1. 中枢价
            center_val = await self._redis.get(self._key(self.KEY_CENTER_PRICE))
            if center_val:
                state.center_price = Decimal(center_val)

            # 2. 上次重建时间
            ts_val = await self._redis.get(self._key(self.KEY_LAST_REBUILD_TS))
            if ts_val:
                state.last_rebuild_ts = int(ts_val)

            # 3. 劣仓调整任务
            raw_bad = await self._redis.get(self._key(self.KEY_TP_ADJUST))
            if raw_bad:
                state.tp_adjust_tasks = [
                    TpAdjustTask.from_redis_dict(item) for item in json.loads(raw_bad)
                ]
                self._logger.info(f"✅ 恢复劣仓调整任务 count={len(state.tp_adjust_tasks)}")

            # 4. 平仓补挂任务
            raw_refill = await self._redis.get(self._key(self.KEY_REFILL))
            if raw_refill:
                state.refill_tasks = [
                    RefillRepostTask.from_redis_dict(item) for item in json.loads(raw_refill)
                ]
                self._logger.info(f"✅ 恢复补仓任务 count={len(state.refill_tasks)}")

            self._logger.info(
                f"✅ 网格状态恢复完成：中枢价={state.center_price}, "
                f"rebuild_ts={state.last_rebuild_ts}"
            )
        except Exception as e:
            self._logger.error(f"❌ 恢复网格状态失败：{e}")

        return state

    async def save_center_price(self, price: Decimal) -> None:
        if not self._redis:
            return
        await self._redis.set(self._key(self.KEY_CENTER_PRICE), str(price))

    async def save_last_rebuild_ts(self, ts: int) -> None:
        if not self._redis:
            return
        await self._redis.set(self._key(self.KEY_LAST_REBUILD_TS), str(ts))

    async def save_tp_adjust_tasks(self, tasks: list[TpAdjustTask]) -> bool:
        if not self._redis:
            self._logger.warning("无 Redis，无法保存网格状态")
            return False
        
        if not tasks:
            await self._redis.delete(self._key(self.KEY_TP_ADJUST))
            self._logger.info("📝 清空劣仓调整任务（删除 key）")
            return True

        payload = [t.to_redis_dict() for t in tasks]
        await self._redis.set(
            self._key(self.KEY_TP_ADJUST),
            json.dumps(payload, ensure_ascii=False),
        )
        self._logger.info(f"📝 保存劣仓调整任务，count={len(tasks)}")
        return True

    async def save_refill_tasks(self, tasks: list[RefillRepostTask]) -> None:
        if not self._redis:
            self._logger.warning("无 Redis，无法保存网格状态")
            return

        if not tasks:
            await self._redis.delete(self._key(self.KEY_REFILL))
            self._logger.info("📝 清空平仓补挂任务（删除 key）")
            return
        payload = [t.to_redis_dict() for t in tasks]
        await self._redis.set(
            self._key(self.KEY_REFILL),
            json.dumps(payload, ensure_ascii=False),
        )
        self._logger.info(f"📝 保存平仓补挂任务，count={len(tasks)}")

    async def clear(self) -> None:
        """策略完全停止时清空"""
        if not self._redis:
            return
        try:
            keys = [
                self._key(self.KEY_CENTER_PRICE),
                self._key(self.KEY_LAST_REBUILD_TS),
                self._key(self.KEY_TP_ADJUST),
                self._key(self.KEY_REFILL),
            ]
            await self._redis.delete(*keys)
            self._logger.info("🧹 策略已停止，Redis 网格状态已清空")
        except Exception as e:
            self._logger.error(f"❌ 清空网格状态失败：{e}")