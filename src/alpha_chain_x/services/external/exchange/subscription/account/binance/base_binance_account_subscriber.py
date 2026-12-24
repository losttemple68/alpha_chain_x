# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Dict, Set, Optional

import aiohttp

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.infrastructure.websocket.client.ws_client import WebSocketClient
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.services.external.exchange.subscription.account.base_account_subscriber import BaseAccountSubscriber
from alpha_chain_x.utils.auth.password_handler import password_handler


class BaseBinanceAccountSubscriber(BaseAccountSubscriber, ABC):
    """币安用户数据流订阅公共骨架：回调管理、消息分发、重连编排"""

    def __init__(self, api_key: str, api_secret_encrypted: str, product_type: ProductType):
        self.api_key = api_key
        self.api_secret = password_handler.decrypt(api_secret_encrypted)
        self.product_type = product_type

        self.ws_client: Optional[WebSocketClient] = None
        self.is_running = False
        self.is_closing = False
        self._reconnecting = False
        self._connecting = False

        self._generation: int = 0
        self.callbacks: Dict[str, Callable[..., Awaitable[Any]]] = {}
        self.lock = asyncio.Lock()
        self._keep_alive_task: Optional[asyncio.Task] = None
        self._bg_tasks: Set[asyncio.Task] = set()

        self._http_session = aiohttp.ClientSession(
            headers={"X-MBX-APIKEY": self.api_key}
        )

    @abstractmethod
    async def _connect(self) -> WebSocketClient:
        """建立连接并完成订阅，返回已连接的 ws_client"""

    @abstractmethod
    def _normalize_message(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """把原始 ws 消息规整成含 'e' 字段的事件 dict；非事件消息返回 None"""

    @abstractmethod
    def _get_event_handlers(self) -> Dict[str, Callable[[Dict[str, Any]], Awaitable[None]]]:
        """返回 事件名 -> handler 映射"""

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    def _make_disconnect_cb(self, generation: int):
        async def _cb():
            await self._on_ws_disconnect(generation)
        return _cb

    async def _safe_callback(self, cb: Callable[..., Awaitable[Any]], *args):
        try:
            await cb(*args)
        except Exception as e:
            logger.exception(f"{str(e)}")

    async def _dispatch_to_callbacks(self, standard_msg: Any):
        for cb in list(self.callbacks.values()):
            self._spawn(self._safe_callback(cb, standard_msg))

    async def _broadcast_message(self, message: Dict[str, Any]):
        try:
            logger.debug(f"[{type(self).__name__}] account_msg: {message}")
            normalized = self._normalize_message(message)
            if normalized is None:
                return

            event = normalized.get("e")
            if not event:
                return

            handler = self._get_event_handlers().get(event)
            if handler:
                await handler(normalized)
            else:
                logger.debug(f"[{type(self).__name__}] 未处理事件: {event}")
        except Exception as e:
            logger.exception(f"{str(e)}")

    async def _reconnect_core(self, reason: str):
        ws_to_close: Optional[WebSocketClient] = None
        keep_alive_task: Optional[asyncio.Task] = None

        async with self.lock:
            if self.is_closing:
                logger.warning(f"[{type(self).__name__}] 正在关闭，放弃重连, reason={reason}")
                return
            if self._reconnecting:
                logger.warning(f"[{type(self).__name__}] 已有重连任务进行中，跳过, reason={reason}")
                return
            self._reconnecting = True

            keep_alive_task = self._keep_alive_task
            self._keep_alive_task = None
            if self.ws_client:
                ws_to_close = self.ws_client
                self.ws_client = None
            self.is_running = False

        if keep_alive_task and keep_alive_task is not asyncio.current_task():
            keep_alive_task.cancel()
            try:
                await keep_alive_task
            except (asyncio.CancelledError, Exception):
                pass

        if ws_to_close:
            try:
                await ws_to_close.close()
            except Exception as e:
                logger.exception(f"[{type(self).__name__}] 关闭旧 ws 失败: {str(e)}")

        await self._before_reconnect(reason)

        try:
            logger.warning(f"[{type(self).__name__}] 开始重连，reason={reason}")
            await self._connect()
        except Exception as e:
            logger.exception(f"[{type(self).__name__}] 重连失败 reason={reason}, {str(e)}")
        finally:
            self._reconnecting = False

    async def _before_reconnect(self, reason: str) -> None:
        """重连前钩子，子类按需覆盖（如 U 本位删除旧 listenKey）"""

    async def _on_ws_disconnect(self, generation: int):
        logger.warning(
            f"[{type(self).__name__}] _on_ws_disconnect: gen={generation}, "
            f"current_gen={self._generation}, is_closing={self.is_closing}, "
            f"is_running={self.is_running}, is_reconnecting={self._reconnecting}"
        )
        if generation != self._generation:
            logger.debug(
                f"[{type(self).__name__}] 忽略 stale disconnect, "
                f"gen={generation}, current={self._generation}"
            )
            return

        async with self.lock:
            if self.is_closing:
                logger.debug(f"[{type(self).__name__}] 正在关闭，忽略断开回调")
                return

        await self._reconnect_core(reason="ws_disconnect")

    async def _connect_guarded(self) -> None:
        async with self.lock:
            if self.is_running or self.is_closing or self._connecting:
                logger.warning(
                    f"[{type(self).__name__}] _connect 跳过: is_running={self.is_running}, "
                    f"is_closing={self.is_closing}, _connecting={self._connecting}"
                )
                return
            self._connecting = True

        ws_client: Optional[WebSocketClient] = None
        try:
            ws_client = await self._connect()
        except Exception as e:
            logger.exception(f"[{type(self).__name__}] {str(e)}")
            async with self.lock:
                self.is_running = False
                self.ws_client = None
            if ws_client:
                try:
                    await ws_client.close()
                except Exception:
                    pass
            raise
        finally:
            async with self.lock:
                self._connecting = False

    async def subscribe_user_data(self, callback: Callable, strategy_id: str) -> bool:
        try:
            need_connect = False
            async with self.lock:
                if strategy_id in self.callbacks:
                    logger.warning(
                        f"[{type(self).__name__}] strategy_id {strategy_id} 重复订阅，覆盖旧回调"
                    )
                self.callbacks[strategy_id] = callback
                logger.info(
                    f"[{type(self).__name__}] strategy_id={strategy_id} 完成订阅，"
                    f"当前订阅总数={len(self.callbacks)}"
                )
                if not self.ws_client:
                    self.is_closing = False
                    need_connect = True

            if need_connect:
                await self._connect_guarded()

            return True
        except Exception as e:
            logger.exception(f"[{type(self).__name__}] subscribe_user_data err:{e}")
            return False

    async def unsubscribe_user_data(self, strategy_id: str) -> bool:
        try:
            async with self.lock:
                if strategy_id not in self.callbacks:
                    logger.warning(f"[{type(self).__name__}] strategy_id不存在 {strategy_id}")
                    return False
                self.callbacks.pop(strategy_id)
                logger.info(
                    f"[{type(self).__name__}] strategy_id={strategy_id} 已取消订阅，"
                    f"剩余订阅总数={len(self.callbacks)}"
                )
                return True
        except Exception as e:
            logger.exception(f"[{type(self).__name__}] unsubscribe err:{e}")
            return False

    def get_callback_count(self) -> int:
        return len(self.callbacks)

    async def disconnect(self) -> None:
        logger.debug(f"[{type(self).__name__}] 停止用户数据订阅")
        ws_to_close: Optional[WebSocketClient] = None
        keep_alive_task: Optional[asyncio.Task] = None

        async with self.lock:
            if self.is_closing:
                return
            self.is_closing = True
            self.is_running = False
            self._generation += 1

            keep_alive_task = self._keep_alive_task
            self._keep_alive_task = None
            ws_to_close = self.ws_client
            self.ws_client = None

        await self._on_closing()

        if keep_alive_task and keep_alive_task is not asyncio.current_task():
            keep_alive_task.cancel()

        if ws_to_close:
            try:
                await ws_to_close.close()
            except Exception as e:
                logger.exception(f"[{type(self).__name__}] 关闭 ws 失败: {str(e)}")

        try:
            await self._http_session.close()
        except Exception as e:
            logger.exception(f"[{type(self).__name__}] 关闭 http session 失败: {str(e)}")

        logger.info(f"[{type(self).__name__}] 已进入关闭状态")

    async def _on_closing(self) -> None:
        """关闭钩子，子类按需覆盖"""