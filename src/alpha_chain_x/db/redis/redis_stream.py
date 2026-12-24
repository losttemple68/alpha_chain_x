# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import json
from typing import Any, AsyncGenerator, Awaitable, Callable, Dict, Generic, Optional, TypeVar

from pydantic import BaseModel
from redis.asyncio import Redis

from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.consts import (
    CONNECTOR_PROXY_TIMEOUT,
    GlobalMessageReply,
    GlobalMessageRequest,
)

T_REQ = TypeVar("T_REQ", bound=BaseModel)
T_REP = TypeVar("T_REP", bound=BaseModel)


# ======================
# 通用工具
# ======================
def _get_field(raw: Dict[Any, Any], field: str) -> Optional[Any]:
    if field in raw:
        return raw[field]
    return raw.get(field.encode())


def _parse_payload(raw: Dict[Any, Any], msg_id: str) -> Optional[dict]:
    payload = _get_field(raw, "payload")
    if payload is None:
        logger.warning(f"StreamRpc 脏消息：缺少payload, msg_id={msg_id}")
        return None

    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = payload.decode("utf-8")
        except UnicodeDecodeError as e:
            logger.warning(f"StreamRpc payload 解码失败 msg_id={msg_id}, err={e}")
            return None

    try:
        return json.loads(payload)
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"StreamRpc payload json解析失败 msg_id={msg_id}, err={e}")
        return None


class _BackoffMixin:
    INIT_BACKOFF: float = 2.0
    MAX_BACKOFF: float = 30.0
    BLOCK_MS: int = 2000
    STREAM_TRIM_LEN: int = 2000

    def _next_backoff(self, cur: float) -> float:
        return min(cur * 2, self.MAX_BACKOFF)


async def _stream_loop(
    *,
    name: str,
    body: Callable[[Redis], Awaitable[None]],
    is_shutdown: Callable[[], bool],
    on_error: Optional[Callable[[Exception], Awaitable[None]]] = None,
    backoff_mixin: _BackoffMixin,
) -> None:
    backoff = backoff_mixin.INIT_BACKOFF
    while not is_shutdown():
        try:
            redis = await get_redis_client()
            backoff = backoff_mixin.INIT_BACKOFF
            await body(redis)
        except asyncio.CancelledError:
            logger.info(f"{name} 循环取消")
            raise
        except Exception as e:
            logger.exception(f"{name} 循环异常: {e}")
            if on_error:
                await on_error(e)

        if is_shutdown():
            break

        logger.warning(f"{name} 将在{backoff}s后重连")
        await asyncio.sleep(backoff)
        backoff = backoff_mixin._next_backoff(backoff)


# ======================
# Client
# ======================
class StreamRpcClient(_BackoffMixin, Generic[T_REQ, T_REP]):
    """Redis Stream RPC Client：XADD 请求流；XREAD 回复流匹配 req_id"""

    def __init__(self, req_channel: str, reply_channel: str):
        self._req_key = f"{req_channel}_stream"
        self._reply_key = f"{reply_channel}_stream"
        self._pending: Dict[str, asyncio.Future] = {}
        self._task: Optional[asyncio.Task] = None
        self._shutdown = False
        self._ready = asyncio.Event()
        self._last_id = "$"

    def _parse_reply(self, raw: dict) -> T_REP:
        return GlobalMessageReply.model_validate(raw)  # type: ignore[return-value]

    async def _fail_pending(self, msg: str) -> None:
        futures, self._pending = list(self._pending.values()), {}
        for f in futures:
            if not f.done():
                f.set_exception(ConnectionError(msg))

    async def _ensure_listener(self) -> None:
        if self._shutdown:
            raise ConnectionError("client shutdown")

        if self._task and not self._task.done():
            await self._ready.wait()
            if self._shutdown:
                raise ConnectionError("client shutdown while waiting")
            return

        if self._task and self._task.done():
            exc = self._task.exception()
            if exc and not isinstance(exc, asyncio.CancelledError):
                logger.warning(f"StreamRpcClient 监听异常退出: {exc}")
            self._task, self._ready = None, asyncio.Event()

        self._task = asyncio.create_task(self._listen_loop())
        await self._ready.wait()
        if self._shutdown:
            raise ConnectionError("client shutdown while starting")

    async def _listen_loop(self) -> None:
        async def body(redis: Redis) -> None:
            logger.info(f"StreamRpcClient 监听启动 {self._reply_key}, last_id={self._last_id}")
            self._ready.set()
            while not self._shutdown:
                res = await redis.xread(
                    streams={self._reply_key: self._last_id},
                    block=self.BLOCK_MS,
                    count=10,
                )
                if not res:
                    continue

                for _, entries in res:
                    for msg_id, raw in entries:
                        self._last_id = msg_id
                        data = _parse_payload(raw, msg_id)
                        if data is None:
                            continue

                        try:
                            reply = self._parse_reply(data)
                            fut = self._pending.pop(getattr(reply, "req_id", None), None)
                            if fut and not fut.done():
                                fut.set_result(reply)
                        except Exception as e:
                            logger.exception(f"StreamRpcClient 回复解析异常 msg_id={msg_id}: {e}")

        async def on_error(_: Exception) -> None:
            await self._fail_pending("stream connection lost, will reconnect")

        try:
            await _stream_loop(
                name="StreamRpcClient",
                body=body,
                is_shutdown=lambda: self._shutdown,
                on_error=on_error,
                backoff_mixin=self,
            )
        except asyncio.CancelledError:
            await self._fail_pending("task cancelled")
            raise
        finally:
            # 唤醒所有等待 _ready 的协程，避免 shutdown/异常时永久阻塞
            self._ready.set()

    async def send_request(self, request: T_REQ, timeout: float = CONNECTOR_PROXY_TIMEOUT) -> Optional[T_REP]:
        try:
            await self._ensure_listener()
        except ConnectionError as e:
            logger.warning(f"StreamRpcClient 未就绪 req_id={getattr(request, 'req_id', '')}: {e}")
            return None

        req_id = getattr(request, "req_id")
        if req_id in self._pending:
            logger.error(f"StreamRpcClient 重复req_id在途: {req_id}")
            return None

        fut = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        try:
            redis = await get_redis_client()
            await redis.xadd(
                self._req_key,
                {"payload": request.model_dump_json()},
                maxlen=self.STREAM_TRIM_LEN,
                approximate=True,
            )
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f"StreamRpcClient 超时 request={request}")
        except ConnectionError:
            logger.error(f"StreamRpcClient 连接中断 request={request}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception(f"StreamRpcClient 发送失败 request={request}: {e}")
        finally:
            existing = self._pending.pop(req_id, None)
            if existing and not existing.done():
                existing.cancel()

        return None

    async def shutdown(self) -> None:
        self._shutdown = True
        self._ready.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self._fail_pending("client shutdown")


# ======================
# Server
# ======================
Handler = Callable[[str, GlobalMessageRequest], Awaitable[GlobalMessageReply]]


class StreamRpcServer(_BackoffMixin):
    """Redis Stream RPC Server：消费组 + XACK + xautoclaim 重投"""

    PENDING_CHECK_INTERVAL: int = 10
    PENDING_MIN_IDLE_MS: int = 30000
    # 重投消息 delivery_count 超过此值直接 ack 丢弃，避免毒消息无限重投
    MAX_DELIVERY_COUNT: int = 5

    def __init__(self, req_channel: str, reply_channel: str, consumer_group: str, consumer_name: str):
        self._req_key = f"{req_channel}_stream"
        self._reply_key = f"{reply_channel}_stream"
        self._group, self._consumer = consumer_group, consumer_name
        self._shutdown = False
        self._pending_task: Optional[asyncio.Task] = None
        self._mode: Optional[str] = None
        self._target_id: Optional[str] = None
        self._handler: Optional[Handler] = None
        # 重投队列元素：(msg_id, req)，ack 需要 msg_id
        self._redeliver: Optional[asyncio.Queue] = None

    def _parse_request(self, raw: dict) -> GlobalMessageRequest:
        return GlobalMessageRequest.model_validate(raw)

    def _build_reply(
        self,
        req: GlobalMessageRequest,
        data: Any = None,
        success: bool = True,
        error: Optional[str] = None,
    ) -> GlobalMessageReply:
        return GlobalMessageReply(
            req_id=req.req_id,
            target_id=req.target_id,
            type=req.type,
            success=success,
            data=data if success else None,
            error=error,
        )

    async def _ensure_group(self, redis: Redis) -> None:
        try:
            await redis.xgroup_create(self._req_key, self._group, id="0", mkstream=True)
            logger.info(f" 消费组创建 stream={self._req_key}, group={self._group}")
        except Exception as e:
            if "BUSYGROUP" not in str(e):
                raise

    async def _safe_ack(self, redis: Redis, msg_id: str) -> None:
        try:
            await redis.xack(self._req_key, self._group, msg_id)
        except Exception as e:
            logger.warning(f" xack失败 msg_id={msg_id}: {e}")

    async def _consume_loop(self, redis: Redis) -> None:
        while not self._shutdown:
            res = await redis.xreadgroup(
                self._group,
                self._consumer,
                streams={self._req_key: ">"},
                block=self.BLOCK_MS,
                count=10,
            )
            if not res:
                continue

            for _, entries in res:
                for msg_id, raw in entries:
                    await self._process_entry(redis, msg_id, raw)

    async def _process_entry(self, redis: Redis, msg_id: str, raw: Dict[Any, Any]) -> None:
        data = _parse_payload(raw, msg_id)
        if data is None:
            await self._safe_ack(redis, msg_id)
            return

        try:
            req = self._parse_request(data)
        except Exception as e:
            logger.exception(f"解析失败 msg_id={msg_id}: {e}")
            await self._safe_ack(redis, msg_id)
            return

        if self._mode == "subscribe":
            await self._dispatch_subscribe(msg_id, req)
        else:
            await self._dispatch_listen(redis, msg_id, req)

    async def _dispatch_subscribe(self, msg_id: str, req: GlobalMessageRequest) -> None:
        """subscribe 模式：入重投队列（带 msg_id），由迭代方 yield 后 ack"""
        if self._redeliver is not None:
            await self._redeliver.put((msg_id, req))

    async def _dispatch_listen(self, redis: Redis, msg_id: str, req: GlobalMessageRequest) -> None:
        if req.target_id != self._target_id:
            # logger.warning(
            #     f"丢弃非本目标 req_id={req.req_id} "
            #     f"recv={self._target_id} msg={req}"
            # )
            await self._safe_ack(redis, msg_id)
            return

        reply = await self._invoke_handler(req)
        if await self._write_reply(redis, reply):
            await self._safe_ack(redis, msg_id)

    async def _invoke_handler(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        try:
            return await self._handler(self._target_id, req)
        except Exception as e:
            logger.exception(f"handler异常 req_id={req.req_id}: {e}")
            return self._build_reply(req, success=False, error=f"handler_exception:{e}")

    async def _write_reply(self, redis: Redis, reply: GlobalMessageReply) -> bool:
        try:
            await redis.xadd(
                self._reply_key,
                {"payload": reply.model_dump_json()},
                maxlen=self.STREAM_TRIM_LEN,
                approximate=True,
            )
            return True
        except Exception as e:
            logger.exception(
                f"回复写入失败，不ack待重投 req_id={reply.req_id}: {e}"
            )
            return False

    async def _pending_recheck_loop(self) -> None:
        """定时 xautoclaim 认领超时 pending 并真正重投处理"""
        while not self._shutdown:
            try:
                redis = await get_redis_client()
                pending = await redis.xpending(self._req_key, self._group)
                count = int(
                    pending.get("pending", 0) if isinstance(pending, dict)
                    else (pending[0] if pending else 0) or 0
                )
                if count > 0:
                    logger.warning(f"pending={count} stream={self._req_key}")
                    await self._reclaim_pending(redis)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"pending巡检异常: {e}")

            await asyncio.sleep(self.PENDING_CHECK_INTERVAL)

    async def _reclaim_pending(self, redis: Redis) -> None:
        """认领超时 pending；delivery_count 超限的直接 ack 丢弃，防毒消息"""
        try:
            # 先查 pending 详情，过滤毒消息
            details = await redis.xpending_range(
                name=self._req_key,
                groupname=self._group,
                min="-",
                max="+",
                count=10,
            )
            poison_ids = []
            for item in details or []:
                msg_id = item.get("message_id") or item.get(0)
                delivery_count = int(item.get("times_delivered") or item.get(3) or 0)
                if delivery_count > self.MAX_DELIVERY_COUNT:
                    logger.error(
                        f"消息重投{delivery_count}次，丢弃 msg_id={msg_id}"
                    )
                    poison_ids.append(msg_id)

            for msg_id in poison_ids:
                await self._safe_ack(redis, msg_id)

            _, claimed, _ = await redis.xautoclaim(
                name=self._req_key,
                groupname=self._group,
                consumername=self._consumer,
                min_idle_time=self.PENDING_MIN_IDLE_MS,
                start_id="0-0",
                count=10,
            )
            for msg_id, raw in claimed or []:
                logger.info(f"xautoclaim 重投 msg_id={msg_id}")
                await self._process_entry(redis, msg_id, raw)
        except Exception as e:
            logger.warning(f"xautoclaim 失败（redis版本过低？）: {e}")

    def _start_pending_task(self) -> None:
        if self._pending_task is None or self._pending_task.done():
            self._pending_task = asyncio.create_task(self._pending_recheck_loop())

    async def _run(self, mode: str) -> None:
        async def body(redis: Redis) -> None:
            await self._ensure_group(redis)
            self._start_pending_task()
            await self._consume_loop(redis)

        await _stream_loop(
            name=f"StreamRpcServer[{mode}]",
            body=body,
            is_shutdown=lambda: self._shutdown,
            backoff_mixin=self,
        )

    def _claim(self, mode: str) -> None:
        if self._mode is not None:
            raise RuntimeError("已有消费循环在运行，listen/subscribe_request 不可并发")
        self._mode = mode

    def _release(self) -> None:
        self._mode = None
        self._target_id = None
        self._handler = None
        self._redeliver = None

    async def listen(self, target_id: str, handler: Handler) -> None:
        """回调模式"""
        self._claim("listen")
        self._target_id, self._handler = target_id, handler
        try:
            await self._run("listen")
        finally:
            self._release()

    async def _drain_redeliver(self, redis: Redis) -> AsyncGenerator[GlobalMessageRequest, None]:
        """排空重投队列，yield 后 ack（msg_id 从队列元素取）"""
        while self._redeliver is not None and not self._redeliver.empty():
            try:
                msg_id, req = self._redeliver.get_nowait()
            except asyncio.QueueEmpty:
                break

            yield req
            await self._safe_ack(redis, msg_id)

    async def _iter_consume(self, redis: Redis) -> AsyncGenerator[GlobalMessageRequest, None]:
        """subscribe 模式内层消费：读 ">"，逐条 yield；yield 正常返回后才 ack"""
        while not self._shutdown:
            async for req in self._drain_redeliver(redis):
                yield req

            res = await redis.xreadgroup(
                self._group,
                self._consumer,
                streams={self._req_key: ">"},
                block=self.BLOCK_MS,
                count=10,
            )
            if not res:
                continue

            for _, entries in res:
                for msg_id, raw in entries:
                    data = _parse_payload(raw, msg_id)
                    if data is None:
                        await self._safe_ack(redis, msg_id)
                        continue

                    try:
                        req = self._parse_request(data)
                    except Exception as e:
                        logger.exception(f"迭代解析失败 msg_id={msg_id}: {e}")
                        await self._safe_ack(redis, msg_id)
                        continue

                    yield req
                    await self._safe_ack(redis, msg_id)

    async def _subscribe_body(self, redis: Redis) -> AsyncGenerator[GlobalMessageRequest, None]:
        await self._ensure_group(redis)
        self._start_pending_task()
        logger.info(f"迭代消费启动 stream={self._req_key}")
        async for req in self._iter_consume(redis):
            yield req

    async def subscribe_request(self) -> AsyncGenerator[GlobalMessageRequest, None]:
        """迭代模式：外层重连外壳，内层交给 _subscribe_body"""
        self._claim("subscribe")
        self._redeliver = asyncio.Queue()
        backoff = self.INIT_BACKOFF
        try:
            while not self._shutdown:
                try:
                    redis = await get_redis_client()
                    backoff = self.INIT_BACKOFF
                    async for req in self._subscribe_body(redis):
                        yield req
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.exception(f"subscribe 异常: {e}")

                if self._shutdown:
                    break

                await asyncio.sleep(backoff)
                backoff = self._next_backoff(backoff)
        finally:
            self._release()

    async def shutdown(self) -> None:
        self._shutdown = True
        if self._pending_task:
            self._pending_task.cancel()
            try:
                await self._pending_task
            except asyncio.CancelledError:
                pass

        # 清理重投队列，避免残留
        if self._redeliver is not None:
            while not self._redeliver.empty():
                try:
                    self._redeliver.get_nowait()
                except asyncio.QueueEmpty:
                    break