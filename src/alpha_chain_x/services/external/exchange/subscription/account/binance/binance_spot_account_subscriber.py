# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, Optional
from urllib.parse import urlencode

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.infrastructure.websocket.client.ws_client import WebSocketClient
from alpha_chain_x.models.enums.binance_enum import BinanceEventType, BinanceStreamUrl
from alpha_chain_x.models.enums.exchange_enum import ProductType, UserEventType
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import BinanceSpotExecutionReport
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData, UserEvent
from .base_binance_account_subscriber import BaseBinanceAccountSubscriber


class BinanceSpotAccountSubscriber(BaseBinanceAccountSubscriber):
    """现货用户数据流：ws-api userDataStream.subscribe.signature"""

    SUBSCRIBE_ACK_TIMEOUT = 5.0

    def __init__(self, api_key: str, api_secret_encrypted: str):
        super().__init__(api_key, api_secret_encrypted, ProductType.SPOT)
        self.ws_api_url = BinanceStreamUrl.WS_SPOT_API
        self._pending_subscribe_ids: Dict[str, asyncio.Future] = {}

    async def _connect(self) -> WebSocketClient:
        async with self.lock:
            self._generation += 1
            generation = self._generation

        ws_client = WebSocketClient(uri=self.ws_api_url)
        logger.debug(f"[BinanceSpotSub] Connecting to {self.ws_api_url}, gen={generation}")
        ws_client.register_callback(self._broadcast_message)
        ws_client.register_disconnect_callback(self._make_disconnect_cb(generation))
        await ws_client.connect()

        await self._subscribe_and_wait_ack(ws_client)

        async with self.lock:
            if self.is_closing:
                logger.warning("[BinanceSpotSub] 连接期间进入关闭状态，放弃注册")
                raise RuntimeError("closing during connect")
            self.ws_client = ws_client
            self.is_running = True

        logger.info(f"[BinanceSpotSub] 用户连接已建立: {self.api_key[:8]}..., gen={generation}")
        return ws_client

    async def _subscribe_and_wait_ack(self, ws_client: WebSocketClient) -> None:
        request_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending_subscribe_ids[request_id] = fut

        try:
            payload = self._build_subscribe_request(request_id)
            logger.info(f"[BinanceSpotSub] 发送 SPOT 用户数据流订阅请求, id={request_id}")
            await ws_client.send(json.dumps(payload))
            result = await asyncio.wait_for(fut, timeout=self.SUBSCRIBE_ACK_TIMEOUT)
            if result.get("status") != 200:
                raise RuntimeError(f"SPOT 订阅被拒绝: {result}")
            logger.info(
                f"[BinanceSpotSub] SPOT 订阅成功: subscriptionId={result.get('result', {}).get('subscriptionId')}"
            )
        finally:
            self._pending_subscribe_ids.pop(request_id, None)

    def _build_subscribe_request(self, request_id: str) -> Dict[str, Any]:
        timestamp = int(time.time() * 1000)
        params = {"apiKey": self.api_key, "timestamp": timestamp}
        query_string = urlencode(sorted(params.items()))
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        return {
            "id": request_id,
            "method": "userDataStream.subscribe.signature",
            "params": {
                "apiKey": self.api_key,
                "timestamp": timestamp,
                "signature": signature,
            },
        }

    def _normalize_message(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if "id" in message and "status" in message:
            self._resolve_subscribe_ack(message)
            return None

        event_payload = message.get("event")
        if not isinstance(event_payload, dict):
            logger.debug(f"[BinanceSpotSub] 非事件消息: {message}")
            return None
        return event_payload

    def _resolve_subscribe_ack(self, message: Dict[str, Any]):
        req_id = message.get("id")
        fut = self._pending_subscribe_ids.get(req_id)
        if fut and not fut.done():
            fut.set_result(message)
        else:
            logger.warning(f"[BinanceSpotSub] 收到未知订阅确认: {message}")

    def _get_event_handlers(self) -> Dict[str, Callable[[Dict[str, Any]], Awaitable[None]]]:
        return {
            BinanceEventType.EXECUTION_REPORT: self._handle_execution_report,
            BinanceEventType.OUTBOUND_ACCOUNT_POSITION: self._handle_outbound_account_position,
            BinanceEventType.EVENT_STREAM_TERMINATED: self._handle_event_stream_terminated,
        }

    async def _handle_execution_report(self, raw_event: Dict[str, Any]):
        """现货订单回报 executionReport，和合约ORDER_TRADE_UPDATE对齐"""
        try:
            spot_report = BinanceSpotExecutionReport(**raw_event)
            order_update_data: Optional[OrderUpdateData] = spot_report.to_general()
        except Exception as parse_err:
            logger.exception(
                f"[BinanceSpotSub] 解析现货executionReport失败: {parse_err}, raw={raw_event}"
            )
            return

        standard_msg = UserEvent(
            event=UserEventType.ORDER_TRADE_UPDATE,
            symbol=order_update_data.symbol,
            data=order_update_data,
        )
        logger.info(f"{standard_msg}: data={order_update_data}")
        await self._dispatch_to_callbacks(standard_msg)

    async def _handle_outbound_account_position(self, raw_event: Dict[str, Any]):
        """现货余额/冻结变动事件 outboundAccountPosition"""
        pass

    async def _handle_event_stream_terminated(self, message: Dict[str, Any]):
        """新版现货订阅会话被服务端终止，触发重连"""
        logger.warning(
            f"[BinanceSpotSub] 收到 eventStreamTerminated，订阅会话被服务端终止，准备重建订阅连接, msg={message}"
        )
        self._spawn(self._reconnect_core(reason="eventStreamTerminated"))

    async def _on_closing(self) -> None:
        for fut in self._pending_subscribe_ids.values():
            if not fut.done():
                fut.cancel()
        self._pending_subscribe_ids.clear()
