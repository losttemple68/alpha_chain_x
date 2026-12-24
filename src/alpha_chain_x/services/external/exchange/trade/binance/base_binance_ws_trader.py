# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import uuid
import hashlib
import hmac
import time
import aiohttp
import asyncio
from abc import ABC, abstractmethod
from typing import Dict, Callable, Optional, Any
from alpha_chain_x.config.settings import settings
from alpha_chain_x.models.enums.binance_enum import BinanceAPIMethod
from alpha_chain_x.services.external.exchange.trade.base_trader import BaseTrader
from alpha_chain_x.utils.serializers import safe_parse_json
from alpha_chain_x.infrastructure.websocket.client.ws_client import WebSocketClient
from alpha_chain_x.infrastructure.logging.logger_factory import logger


DEFAULT_RECV_WINDOW = 5000


class BaseBinanceWsTrader(BaseTrader, ABC):
    """币安 WS-API 通用基类，现货、合约共用
    子类必须实现：
    - ws_url
    - get_binance_server_time
    - _handle_business_response 业务响应解析
    """

    def __init__(
        self,
        api_key: str,
        api_secret_encrypted: str
    ):
        super().__init__(api_key, api_secret_encrypted)
        self.ws_client = WebSocketClient(uri=self.ws_url)
        self.ws_client.register_callback(self._handle_message)
        self.ws_client.register_on_connect(self._on_connect)

        self.connected = False
        self.authenticated = False
        self.is_closing = False

        self.lock = asyncio.Lock()
        self.strategy_callbacks: Dict[str, Callable] = {}
        self.request_id_map: Dict[str, tuple[str, BinanceAPIMethod]] = {}
        self.on_destroy_callback: Optional[Callable] = None
        self._http_session = aiohttp.ClientSession()

    @property
    @abstractmethod
    def ws_url(self) -> str:
        """子类提供ws地址"""
        pass

    async def register_callback(self, strategy_id: str, callback: Callable) -> bool:
        async with self.lock:
            if strategy_id in self.strategy_callbacks:
                raise Exception(f"策略 {strategy_id} 已注册回调 strategy_id={strategy_id}")
            self.strategy_callbacks[strategy_id] = callback
        logger.debug(f"注册回调 | strategy={strategy_id} | 总数={len(self.strategy_callbacks)}")
        return True

    async def unregister_callback(self, strategy_id: str) -> bool:
        async with self.lock:
            if strategy_id not in self.strategy_callbacks:
                logger.warning(f"策略无回调 strategy_id={strategy_id}")
                return False
            self.strategy_callbacks.pop(strategy_id)
        logger.debug(f"注销回调 | strategy={strategy_id} | 剩余={len(self.strategy_callbacks)}")
        return True

    def get_callback_count(self) -> int:
        return len(self.strategy_callbacks)

    async def connect(self):
        if self.connected:
            return True
        try:
            logger.info(f"连接币安 WS-API：{self.ws_url}")
            if await self.ws_client.connect():
                self.connected = True
                return True
            else:
                logger.error("连接币安 WS-API 失败")
                return False
        except Exception as e:
            logger.exception(f"WS连接失败: {str(e)}")
            self.connected = False
            return False

    async def _on_connect(self):
        self.authenticated = True
        logger.info("WebSocket 已连接")

    async def _handle_message(self, message: Any):
        try:
            data = safe_parse_json(message)
            if not data:
                return
            if self._handle_pong(data):
                return
            await self._handle_business_response(data)
        except Exception:
            logger.exception("WS处理消息异常")

    def _handle_pong(self, data: Any) -> bool:
        if isinstance(data, dict) and data.get("result") == "pong":
            logger.debug(f"recv pong:{data}")
            return True
        return False

    def _generate_signature(self, params: Dict) -> str:
        query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        if not self.api_secret:
            return ""
        return hmac.new(
            self.api_secret.encode(),
            query.encode(),
            hashlib.sha256
        ).hexdigest()

    async def send_request(
        self,
        method: BinanceAPIMethod,
        params: Dict,
        strategy_id: str
    ) -> str:
        if not self.connected or not self.authenticated:
            logger.error("客户端未连接或未认证")
            return ""

        request_id: Optional[str] = None
        try:
            sync_params = params.copy()
            sync_params["apiKey"] = self.api_key
            sync_params["timestamp"] = await self._get_synced_timestamp()
            sync_params["recvWindow"] = DEFAULT_RECV_WINDOW
            sync_params["signature"] = self._generate_signature(sync_params)

            request_id = str(uuid.uuid4())
            msg = {
                "id": request_id,
                "method": method.value,
                "params": sync_params
            }
            async with self.lock:
                self.request_id_map[request_id] = (strategy_id, method)
            await self.ws_client.send(msg)
            return request_id
        except Exception as e:
            logger.exception(f"发送请求异常 {str(e)}")
            if request_id:
                async with self.lock:
                    self.request_id_map.pop(request_id, None)
            return ""

    async def ping(self):
        if self.connected:
            logger.debug("ping binance ws")
            await self.ws_client.send({"method": "ping"})

    async def close(self):
        if self.is_closing:
            return
        self.is_closing = True
        try:
            if self.ws_client:
                await self.ws_client.close()
            await self._http_session.close()
        except Exception:
            pass
        self.connected = False
        self.authenticated = False
        logger.info("WS连接已安全关闭")

    @abstractmethod
    async def get_binance_server_time(self) -> int:
        """子类实现：现货/合约各自的server time接口"""
        ...

    @abstractmethod
    async def _handle_business_response(self, data: Dict[str, Any]) -> None:
        """子类实现：各自的返回体解析、转回调消息"""
        ...

    async def _get_synced_timestamp(self) -> int:
        if not settings.DEBUG_MODE:
            return int(time.time() * 1000)

        srv = await self.get_binance_server_time()
        local = int(time.time() * 1000)
        if abs(local - srv) > 1000:
            return srv
        return srv