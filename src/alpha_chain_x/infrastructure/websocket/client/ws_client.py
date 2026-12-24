# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import inspect
import json
import websockets
from typing import List, Optional, Union, Callable, Awaitable, Any
from alpha_chain_x.config.settings import settings
from alpha_chain_x.infrastructure.logging.logger_factory import logger


DEFAULT_RECONNECT_INTERVAL = 5
DEFAULT_MAX_RECONNECT = 1000
CONNECT_TIMEOUT = 30
DEFAULT_CALLBACK_TIMEOUT = 5.0
PING_INTERVAL = None
PING_TIMEOUT = 600.0


class WebSocketClient:
    """异步WebSocket客户端 修复版 - 区分异常来源，消除重复重连任务"""
    def __init__(self, uri: str, reconnect_interval: int = DEFAULT_RECONNECT_INTERVAL,
                 max_reconnect: int = DEFAULT_MAX_RECONNECT, timeout: Optional[int] = None):
        self.uri = uri
        self.reconnect_interval = reconnect_interval
        self.max_reconnect = max_reconnect
        self.websocket: Optional[Any] = None
        self.connected = False
        self.reconnect_count = 0

        self.callbacks: List[Callable[[Any], Awaitable[None]]] = []
        self.on_connect_callbacks: List[Callable[[], Awaitable[None]]] = []
        self.on_disconnect_callbacks: List[Callable[[], Awaitable[None]]] = []

        self.receive_task: Optional[asyncio.Task] = None
        self.reconnect_lock = asyncio.Lock()

        self.callback_lock = asyncio.Lock()
        self._closing = False
        self.receive_timeout = None
        self.callback_timeout = DEFAULT_CALLBACK_TIMEOUT
        logger.info(f"WebSocketClient initialized with uri={self.uri}, timeout={self.receive_timeout}")

    async def connect(self):
        if self.connected or self._closing:
            logger.warning("Already connected or closing, cannot connect again.")
            return False
        try:
            logger.info(f"Connecting to {self.uri}, proxy={settings.PROXY_URL}")

            self.websocket = await websockets.connect(
                self.uri,
                open_timeout=CONNECT_TIMEOUT,
                close_timeout=1.0,
                ping_interval=PING_INTERVAL,
                ping_timeout=PING_TIMEOUT,
                proxy=settings.PROXY_URL,
            )

            self.connected = True
            self.reconnect_count = 0
            self.receive_task = asyncio.create_task(self._listen_forever())
            await self._run_on_connect_callbacks()
            return True
        except websockets.exceptions.InvalidURI as e:
            logger.error(f"[{self.uri}] 连接失败: URI非法 {e}")
        except websockets.exceptions.ProxyError as e:
            logger.error(f"[{self.uri}] 连接失败: 代理异常 ProxyError {e}")
        except TimeoutError as e:
            logger.print_full_stack()
            logger.error(f"[{self.uri}] 连接失败: 握手超时 TimeoutError {e}")
        except OSError as e:
            # DNS解析失败 / TCP无法建立连接
            logger.error(f"[{self.uri}] 连接失败: OS网络异常(DNS/防火墙?) {e}")
        except Exception as e:
            logger.exception(f"[{self.uri}] Connection failed: {e}")

        self.connected = False
        self.websocket = None
        return False

    async def _run_on_connect_callbacks(self):
        callbacks = list(self.on_connect_callbacks)
        for callback in callbacks:
            try:
                logger.debug(f"Running on_connect callback: {callback}")
                await asyncio.wait_for(callback(), timeout=self.callback_timeout)
            except Exception as e:
                logger.exception(f"OnConnect callback failed: {e}")

    async def _run_on_disconnect_callbacks(self):
        callbacks = list(self.on_disconnect_callbacks)
        for callback in callbacks:
            try:
                await asyncio.wait_for(callback(), timeout=self.callback_timeout)
            except Exception as e:
                logger.exception(f"OnDisconnect callback failed: {e}")

    async def _listen_forever(self):
        try:
            while self.connected and not self._closing:
                if self.websocket is None:
                    logger.error("WebSocket instance is None, triggering reconnect")
                    self.connected = False
                    break
                message = await self.websocket.recv()
                await self._process_message(message)

        except websockets.ConnectionClosedOK as e:
            logger.warning(f"Connection closed by server (OK), code={e.code}, reason={e.reason}")
            self.connected = False
        except websockets.ConnectionClosedError as e:
            if "ping timeout" in str(e.reason).lower():
                logger.warning(f"Connection closed: PING TIMEOUT！ping_interval={PING_INTERVAL}, ping_timeout={PING_TIMEOUT}, code={e.code}, reason={e.reason}")
            else:
                logger.warning(f"Connection closed by server (Error), code={e.code}, reason={e.reason}")
            self.connected = False
        except Exception as e:
            logger.exception(f"Error in receive loop: {e}")
            self.connected = False
        finally:
            self.receive_task = None
            self.websocket = None
            await self._run_on_disconnect_callbacks()
        if not self._closing:
            await self._handle_reconnect()

    async def _process_message(self, message: str):
        try:
            data = json.loads(message) if isinstance(message, str) else message
        except json.JSONDecodeError as e:
            logger.error(f"消息JSON解析失败: {e}\n原始消息: {message[:200]}...")
            return

        async with self.callback_lock:
            callbacks = list(self.callbacks)

        for callback in callbacks:
            if callback:
                asyncio.create_task(self._run_callback_safe(callback, data))

    async def _run_callback_safe(self, callback, data):
        try:
            await callback(data)
        except Exception as e:
            logger.exception(f"回调执行失败: {callback.__name__}: {e}")

    async def send(self, message: Union[str, dict]):
        if not self.connected or self.websocket is None or self._closing:
            logger.warning("Not connected, cannot send")
            return False
        try:
            if isinstance(message, dict):
                message = json.dumps(message)
            await self.websocket.send(message)
            return True
        except Exception as e:
            logger.warning(f"Send failed: {e}")
            self.connected = False
            self.websocket = None
            return False

    async def _handle_reconnect(self):
        """重连逻辑，锁保证同一实例只有一套重连循环在跑"""
        if self._closing:
            return False
        if self.reconnect_lock.locked():
            logger.warning("Another reconnect task is running, skip duplicate reconnect")
            return False

        async with self.reconnect_lock:
            while True:
                if self._closing:
                    return False
                if self.connected:
                    logger.info("Already re‑connected, exit reconnect loop")
                    return True
                if self.reconnect_count >= self.max_reconnect:
                    logger.error("Max reconnect attempts reached, giving up.")
                    return False

                self.reconnect_count += 1
                delay = self.reconnect_interval * (2 ** (self.reconnect_count - 1))
                delay = min(delay, 60)
                logger.info(f"Reconnecting attempt ({self.reconnect_count}/{self.max_reconnect}) in {delay}s...")
                await asyncio.sleep(delay)

                ok = await self.connect()
                if ok:
                    logger.info("Reconnect success!")
                    return True

    def register_callback(self, callback: Callable[[Any], Awaitable[None]]):
        if callable(callback) and inspect.iscoroutinefunction(callback):
            asyncio.create_task(self._safe_add_callback(callback))

    async def _safe_add_callback(self, callback: Callable[[Any], Awaitable[None]]):
        async with self.callback_lock:
            if callback not in self.callbacks:
                self.callbacks.append(callback)
                logger.debug(f"Callback registered: {callback.__name__ if hasattr(callback, '__name__') else 'anonymous'}")
            else:
                logger.warning(f"Callback already registered: {callback.__name__ if hasattr(callback, '__name__') else 'anonymous'}")

    def unregister_callback(self, callback: Callable[[Any], Awaitable[None]]):
        asyncio.create_task(self._safe_remove_callback(callback))

    async def _safe_remove_callback(self, callback: Callable[[Any], Awaitable[None]]):
        async with self.callback_lock:
            if callback in self.callbacks:
                self.callbacks.remove(callback)
                logger.debug(f"Callback unregistered: {callback.__name__ if hasattr(callback, '__name__') else 'anonymous'}")
            else:
                logger.warning(f"Callback not found: {callback.__name__ if hasattr(callback, '__name__') else 'anonymous'}")

    def register_on_connect(self, callback: Callable[[], Awaitable[None]]):
        if callable(callback) and callback not in self.on_connect_callbacks:
            self.on_connect_callbacks.append(callback)
            cb_name = getattr(callback, '__name__', repr(callback))
            logger.info(f"OnConnect callback registered: {cb_name}")

    def unregister_on_connect(self, callback: Callable[[], Awaitable[None]]):
        if callback in self.on_connect_callbacks:
            self.on_connect_callbacks.remove(callback)
            cb_name = getattr(callback, '__name__', repr(callback))
            logger.info(f"OnConnect callback unregistered: {cb_name}")

    def register_disconnect_callback(self, callback: Callable[[], Awaitable[None]]):
        if callable(callback) and callback not in self.on_disconnect_callbacks:
            self.on_disconnect_callbacks.append(callback)
            cb_name = getattr(callback, '__name__', repr(callback))
            logger.info(f"OnDisconnect callback registered: {cb_name}")

    def unregister_disconnect_callback(self, callback: Callable[[], Awaitable[None]]):
        if callback in self.on_disconnect_callbacks:
            self.on_disconnect_callbacks.remove(callback)
            cb_name = getattr(callback, '__name__', repr(callback))
            logger.info(f"OnDisconnect callback unregistered: {cb_name}")

    def is_connected(self) -> bool:
        return self.connected and not self._closing

    async def close(self):
        if self._closing:
            return
        self._closing = True

        try:
            if self.receive_task:
                self.receive_task.cancel()
                try:
                    await self.receive_task
                except asyncio.CancelledError:
                    pass
            self.receive_task = None

            if self.websocket:
                try:
                    await self.websocket.close()
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            self.connected = False
            self.websocket = None
            logger.info("WebSocket closed")

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
