# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Callable, Tuple, Optional, Any
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger

ORDER_QUEUE_MAX_SIZE = 8
# 单任务从入队到拿结果的超时（秒）
ORDER_TASK_TIMEOUT = 3.0
# stop() 等待消费者退出的超时（秒）
ORDER_STOP_TIMEOUT = 5.0

TASK_ITEM_TYPE = Tuple[Callable[..., Any], tuple, dict, asyncio.Future]


class OrderTaskQueue:
    def __init__(self, logger: UvicLogger):
        self.logger = logger
        self._order_task_queue: asyncio.Queue[TASK_ITEM_TYPE] = asyncio.Queue(
            maxsize=ORDER_QUEUE_MAX_SIZE
        )
        self._running = False
        self._consumer_task: Optional[asyncio.Task] = None

    async def start(self):
        if self._running:
            return
        self._running = True
        self._consumer_task = asyncio.create_task(self._loop())

    async def stop(self):
        if not self._running:
            return
        self._running = False

        if self._consumer_task and not self._consumer_task.done():
            self._consumer_task.cancel()
            try:
                await asyncio.wait_for(
                    self._consumer_task, timeout=ORDER_STOP_TIMEOUT
                )
            except asyncio.CancelledError:
                pass
            except asyncio.TimeoutError:
                self.logger.warning(
                    "order consumer stop timeout after %ss, give up waiting",
                    ORDER_STOP_TIMEOUT,
                )

        while not self._order_task_queue.empty():
            try:
                _, _, _, fut = self._order_task_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if not fut.done():
                fut.set_exception(RuntimeError("OrderTaskQueue stopped"))
            self._order_task_queue.task_done()

    async def execute_safely(self, func, *args, **kwargs):
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        item = (func, args, kwargs, fut)

        # 1) 入队（带超时）
        try:
            await asyncio.wait_for(
                self._order_task_queue.put(item), timeout=ORDER_TASK_TIMEOUT
            )
        except asyncio.CancelledError:
            if not fut.done():
                fut.cancel()
            raise
        except asyncio.TimeoutError:
            if not fut.done():
                fut.set_exception(
                    asyncio.TimeoutError("OrderTaskQueue put timeout")
                )
            self.logger.warning(
                "order task put timeout after %ss", ORDER_TASK_TIMEOUT
            )
            raise

        # 2) 等结果（带超时，但不取消 fut，任务照常执行）
        done, _ = await asyncio.wait({fut}, timeout=ORDER_TASK_TIMEOUT)
        if not done:
            fut.add_done_callback(
                lambda f: f.exception() if not f.cancelled() else None
            )
            self.logger.warning(
                "order task wait timeout after %ss", ORDER_TASK_TIMEOUT
            )
            raise asyncio.TimeoutError()
        return fut.result()

    async def _loop(self):
        while self._running:
            item = None
            try:
                item = await self._order_task_queue.get()
                fn, args, kwargs, fut = item
                await self._run_safe(fn, args, kwargs, fut)
            except asyncio.CancelledError:
                if item is not None:
                    _, _, _, fut = item
                    if not fut.done():
                        fut.set_exception(RuntimeError("OrderTaskQueue stopped"))
                self.logger.warning("order consumer loop cancelled")
                raise
            finally:
                if item is not None:
                    self._order_task_queue.task_done()

    async def _run_safe(self, fn, args, kwargs, fut):
        if fut.done():
            return
        try:
            result = await fn(*args, **kwargs)
        except asyncio.CancelledError:
            if not fut.done():
                fut.cancel()
            return
        except Exception as e:
            self.logger.exception("order task execute failed")
            if not fut.done():
                fut.set_exception(e)
        else:
            if not fut.done():
                fut.set_result(result)