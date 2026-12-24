# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import json
from typing import Dict, Generic, Optional, TypeVar
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.consts import GlobalMessageReply

T_REQ = TypeVar("T_REQ", bound=BaseModel)
T_REP = TypeVar("T_REP", bound=BaseModel)


class RedisRpcClient(Generic[T_REQ, T_REP]):
    """
    Redis Pub‑Sub 实现的 RPC 客户端
    常驻 pubsub 监听 + Future pending 映射，断线自动重建监听
    """
    # 重连退避常量
    INIT_BACKOFF: float = 2.0
    MAX_BACKOFF: float = 30.0

    def __init__(self, req_channel: str, reply_channel: str):
        self._req_ch: str = req_channel
        self._reply_ch: str = reply_channel
        self._pending: Dict[str, asyncio.Future] = {}
        self._listen_task: Optional[asyncio.Task] = None
        self._shutdown: bool = False
        self._sub_ready_event = asyncio.Event()

    async def _fail_all_pending(self, msg: str = "rpc connection lost"):
        """连接断开，主动失败所有等待中的请求"""
        futures = list(self._pending.values())
        self._pending.clear()
        for fut in futures:
            if not fut.done():
                fut.set_exception(ConnectionError(msg))

    async def _ensure_listener(self) -> None:
        """检测监听任务是否存活，死掉就重启"""
        if self._shutdown:
            return

        if self._listen_task is not None:
            if not self._listen_task.done():
                await self._sub_ready_event.wait()
                return
            # 任务已结束，清理旧对象
            exc = self._listen_task.exception()
            if exc:
                logger.warning(f"RPC监听任务异常退出, err={exc}")
            self._listen_task = None
            self._sub_ready_event.clear()

        # 新建监听任务
        self._listen_task = asyncio.create_task(self._listen_loop())
        await self._sub_ready_event.wait()

    async def _listen_loop(self):
        """外层while永久循环：断线自动重建pubsub长连接（去掉递归自启动）"""
        backoff = self.INIT_BACKOFF

        while not self._shutdown:
            pubsub: Optional[PubSub] = None
            try:
                redis_client: Redis = await get_redis_client()
                pubsub = redis_client.pubsub()
                await pubsub.subscribe(self._reply_ch)
                logger.info(f"RPC‑Client 回复通道已订阅: {self._reply_ch}")
                self._sub_ready_event.set()
                backoff = self.INIT_BACKOFF  # 连接成功重置退避时间

                async for msg in pubsub.listen():
                    if msg.get("type") != "message":
                        continue
                    try:
                        raw_data = json.loads(msg["data"])
                        reply: T_REP = self._reply_model_parse(raw_data)
                        req_id: str = getattr(reply, "req_id")
                        fut = self._pending.pop(req_id, None)
                        if fut and not fut.done():
                            fut.set_result(reply)
                    except Exception as e:
                        logger.exception(f"RPC 回复解析异常: {e}")

            except asyncio.CancelledError:
                logger.info("RPC‑Client 监听循环任务取消")
                await self._fail_all_pending("rpc task cancelled")
                break

            except Exception as e:
                logger.exception(f"RPC‑Client 监听循环异常: {e}")
                await self._fail_all_pending("rpc connection lost, will reconnect")

            finally:
                self._sub_ready_event.clear()
                if pubsub is not None:
                    try:
                        await pubsub.close()
                    except Exception:
                        pass

            if self._shutdown:
                break

            logger.warning(f"RPC‑Client 将在{backoff}s后重启监听")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self.MAX_BACKOFF)

    def _reply_model_parse(self, raw: dict) -> T_REP:
        """子类重写，把dict转为响应模型"""
        raise NotImplementedError

    async def send_request(
        self,
        request: T_REQ,
        timeout: float
    ) -> Optional[T_REP]:
        try:
            await self._ensure_listener()
        except ConnectionError as e:
            logger.warning(f"RPC订阅未就绪 req_id={getattr(request,'req_id')}, err={e}")
            return None

        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        req_id: str = getattr(request, "req_id")
        self._pending[req_id] = fut
        try:
            redis = await get_redis_client()
            payload = request.model_dump_json()
            await redis.publish(self._req_ch, payload)
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f"RPC请求超时 req_id={req_id}, channel={self._req_ch}")
            return None
        except ConnectionError:
            logger.error(f"RPC连接中断,请求失败 req_id={req_id}")
            return None
        except Exception as e:
            logger.exception(f"RPC发送请求失败 req_id={req_id}, err:{e}")
            return None
        finally:
            self._pending.pop(req_id, None)

    async def shutdown(self):
        """优雅关闭后台监听任务"""
        self._shutdown = True
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass


class RedisRpcServer:
    """
    Redis Pub‑Sub RPC 服务端：断线自动重连
    handler 现在签名：async def handler(target_id, req) -> GlobalMessageReply
    """
    # 重连退避常量
    INIT_BACKOFF: float = 2.0
    MAX_BACKOFF: float = 30.0

    def __init__(self, req_channel: str, reply_channel: str):
        self._req_ch = req_channel
        self._reply_ch = reply_channel
        self._shutdown: bool = False

    async def listen(self, target_id: str, handler, stop_event: asyncio.Event):
        """带自动重连循环 + 指数退避，支持单target独立停止"""
        backoff = self.INIT_BACKOFF
        # 两个停止条件：全局shutdown OR 当前策略stop_event
        while not self._shutdown and not stop_event.is_set():
            pubsub: Optional[PubSub] = None
            try:
                redis: Redis = await get_redis_client()
                pubsub = redis.pubsub()
                await pubsub.subscribe(self._req_ch)
                logger.info(f"✅ 目标 {target_id} RPC监听已启动, channel:{self._req_ch}")
                backoff = self.INIT_BACKOFF

                # 轮询读取，不再用async for阻塞迭代器
                while not self._shutdown and not stop_event.is_set():
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    if msg is None:
                        continue
                    if msg.get("type") != "message":
                        continue

                    try:
                        raw = json.loads(msg["data"])
                        req = self._request_model_parse(raw)
                        if req.target_id != target_id:
                            logger.warning(
                                f"RPC收到非本目标消息，丢弃 req_id={req.req_id},recv_target={target_id},msg_target={req.target_id}")
                            continue

                        try:
                            reply: GlobalMessageReply = await handler(target_id, req)
                        except Exception as e:
                            logger.exception(f"RPC Handler 抛出未捕获异常 req_id={req.req_id}")
                            reply = GlobalMessageReply(
                                req_id=req.req_id,
                                target_id=req.target_id,
                                type=req.type,
                                success=False,
                                error=f"handler_exception:{str(e)}"
                            )
                        payload = reply.model_dump_json()
                        await redis.publish(self._reply_ch, payload)
                    except Exception as e:
                        logger.exception(f"RPC‑Server外层消息解析失败: {e}")

            except Exception as e:
                logger.exception(f"RPC‑Server 监听循环异常(target={target_id}): {e}")
            finally:
                if pubsub:
                    try:
                        await pubsub.close()
                    except Exception:
                        pass

            if self._shutdown or stop_event.is_set():
                logger.info(f"RPC listen 退出 target_id={target_id}, "
                          f"stop_event={stop_event.is_set()}, global_shutdown={self._shutdown}")
                break

            logger.warning(f"RPC‑Server {target_id} 将在{backoff}s后重启监听")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self.MAX_BACKOFF)

        logger.info(
            f"RPC listen 退出 target_id={target_id}, "
            f"stop_event={stop_event.is_set()}, global_shutdown={self._shutdown}"
        )

    def _request_model_parse(self, raw: dict):
        raise NotImplementedError

