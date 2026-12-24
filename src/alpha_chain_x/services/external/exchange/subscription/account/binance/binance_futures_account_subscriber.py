# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import time
from decimal import Decimal
from typing import Any, Awaitable, Callable, Dict, Optional

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.infrastructure.websocket.client.ws_client import WebSocketClient
from alpha_chain_x.models.enums.binance_enum import BinanceEventType, BinanceStreamUrl
from alpha_chain_x.models.enums.exchange_enum import ProductType, UserEventType
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import BinanceOrderUpdateData
from alpha_chain_x.models.pydantic_models.internal.exchange.order import (
    FundingFee, OrderUpdateData, UserEvent,
)
from .base_binance_account_subscriber import BaseBinanceAccountSubscriber


class BinanceFuturesAccountSubscriber(BaseBinanceAccountSubscriber):
    """U 本位合约用户数据流：REST listenKey + WS 私有流"""
    KEEP_ALIVE_INTERVAL = 30 * 60
    KEEP_ALIVE_RETRY_INTERVAL = 60
    LISTEN_KEY_MAX_LIFETIME = 23 * 60 * 60

    def __init__(self, api_key: str, api_secret_encrypted: str):
        super().__init__(api_key, api_secret_encrypted, ProductType.USDT_FUTURES)
        self.base_private_url = BinanceStreamUrl.WS_PRIVATE_STREAM
        self.base_rest_url = BinanceStreamUrl.BASE_UF_REST_URL
        self.listen_key_path = BinanceStreamUrl.PATH_FUTURES_LISTEN_KEY

        self.listen_key: Optional[str] = None
        self.listen_key_created_at: Optional[float] = None
        self._pending_listen_key: Optional[str] = None

    async def _connect(self) -> WebSocketClient:
        new_key = await self._get_listen_key()
        ws_url = self._build_ws_url(new_key)

        async with self.lock:
            self._generation += 1
            generation = self._generation

        ws_client = WebSocketClient(uri=ws_url)
        logger.debug(f"[BinanceFuturesSub] Connecting to {ws_url}, gen={generation}")
        ws_client.register_callback(self._broadcast_message)
        ws_client.register_disconnect_callback(self._make_disconnect_cb(generation))
        await ws_client.connect()

        async with self.lock:
            if self.is_closing:
                logger.warning("[BinanceFuturesSub] 连接期间进入关闭状态，放弃注册")
                raise RuntimeError("closing during connect")
            self.ws_client = ws_client
            self.listen_key = new_key
            self.listen_key_created_at = time.time()
            self.is_running = True

        self._start_keep_alive(generation)
        logger.info(f"[BinanceFuturesSub] 用户连接已建立: {self.api_key[:8]}..., gen={generation}")
        return ws_client

    def _build_ws_url(self, listen_key: str) -> str:
        return f"{self.base_private_url}/ws?listenKey={listen_key}"

    def _normalize_message(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return message

    def _get_event_handlers(self) -> Dict[str, Callable[[Dict[str, Any]], Awaitable[None]]]:
        return {
            BinanceEventType.ORDER_TRADE_UPDATE: self._handle_order_update,
            BinanceEventType.ACCOUNT_UPDATE: self._handle_account_update,
            BinanceEventType.LISTEN_KEY_EXPIRED: self._handle_listen_key_expired,
        }

    async def _handle_order_update(self, order_data: Dict[str, Any]):
        try:
            inner_order_dict = order_data["o"]
            binance_order = BinanceOrderUpdateData(**inner_order_dict)
            order_update_data: Optional[OrderUpdateData] = binance_order.to_general()
        except KeyError:
            logger.error(f"订单ws消息缺失o字段，原始数据：{order_data}")
            return
        except Exception as parse_err:
            logger.exception(
                f"解析币安订单内层数据失败: {parse_err}, raw_inner={order_data.get('o')}"
            )
            return

        standard_msg = UserEvent(
            event=UserEventType.ORDER_TRADE_UPDATE,
            symbol=order_update_data.symbol,
            data=order_update_data,
        )
        logger.info(f"{standard_msg}: data={order_update_data}")
        await self._dispatch_to_callbacks(standard_msg)

    async def _handle_account_update(self, account_data: Dict[str, Any]):
        try:
            trigger_reason = account_data["a"]["m"]
            if trigger_reason != BinanceEventType.FUNDING_FEE:
                return

            symbol = account_data["a"]["S"]
            funding_ts = account_data["T"]
            balance_items = account_data["a"]["B"]

            incomes = [Decimal(item["bc"]) for item in balance_items]
            while len(incomes) < 2:
                incomes.append(Decimal("0"))

            funding_fee = FundingFee(
                symbol=symbol,
                first_income=incomes[0],
                second_income=incomes[1],
                funding_timestamp=funding_ts,
            )
            logger.info(f"解析资金费: {funding_fee.model_dump()}")
            standard_msg = UserEvent(
                event=UserEventType.FUNDING_FEE,
                symbol=symbol,
                data=funding_fee,
            )
            await self._dispatch_to_callbacks(standard_msg)
        except Exception as e:
            logger.exception(f"_handle_account_update error: {e}")

    async def _handle_listen_key_expired(self, message: Dict[str, Any]):
        expired_key = message.get("listenKey")
        logger.warning(
            f"[BinanceFuturesSub] 收到listenKeyExpired事件，过期key={expired_key}，"
            f"当前key={self.listen_key}，准备重建连接"
        )
        async with self.lock:
            if self.listen_key != expired_key:
                logger.warning(
                    f"[BinanceFuturesSub] 过期key与当前内存key不一致，跳过处理，"
                    f"expired={expired_key}, current={self.listen_key}"
                )
                return
        self._spawn(self._reconnect_core(reason=f"listenKeyExpired:{expired_key}"))

    async def _get_listen_key(self) -> str:
        url = f"{self.base_rest_url}{self.listen_key_path}"
        async with self._http_session.post(url) as response:
            if response.status == 200:
                new_key = (await response.json())["listenKey"]
                logger.info(f"[BinanceFuturesSub] 获取新 listenKey: {new_key}")
                return new_key
            raise Exception(f"listenKey 获取失败: {await response.text()}")

    async def _delete_listen_key(self, listen_key: Optional[str]) -> None:
        if not listen_key:
            return
        url = f"{self.base_rest_url}{self.listen_key_path}"
        try:
            async with self._http_session.delete(
                url,
                headers={"X-MBX-APIKEY": self.api_key},
                params={"listenKey": listen_key},
            ) as response:
                if response.status in (200, 204):
                    logger.info(f"[BinanceFuturesSub] 已删除 listenKey: {listen_key[:8]}...")
                    return
                text = await response.text()
                logger.warning(
                    f"[BinanceFuturesSub] 删除 listenKey 失败: status={response.status}, {text}"
                )
        except Exception as e:
            logger.exception(f"[BinanceFuturesSub] 删除 listenKey 异常: {str(e)}")

    async def _keep_alive(self, listen_key: str) -> bool:
        url = f"{self.base_rest_url}{self.listen_key_path}"
        params = {"listenKey": listen_key}
        logger.debug(f"[BinanceFuturesSub] 保活: {url}, params={params}")
        try:
            async with self._http_session.put(url, params=params) as response:
                if response.status == 200:
                    return True
                logger.error(
                    f"listenKey 保活失败: {response.status}, {await response.text()}"
                )
                return False
        except Exception as e:
            logger.exception(f"listenKey保活失败 {str(e)}")
        return False

    def _start_keep_alive(self, generation: int):
        if self._keep_alive_task:
            self._keep_alive_task.cancel()
            self._keep_alive_task = None

        async def keep_alive_loop():
            while True:
                try:
                    await asyncio.sleep(self.KEEP_ALIVE_INTERVAL)
                    async with self.lock:
                        if generation != self._generation:
                            logger.info(
                                f"[BinanceFuturesSub] keep_alive 退出: stale gen={generation}, "
                                f"current={self._generation}"
                            )
                            return
                        current_key = self.listen_key
                        created_at = self.listen_key_created_at

                    if not current_key:
                        logger.info("[BinanceFuturesSub] keep_alive 退出: listen_key 为空")
                        return

                    if created_at and time.time() - created_at > self.LISTEN_KEY_MAX_LIFETIME:
                        logger.error(
                            f"[BinanceFuturesSub] listenKey 已达最大生命周期，主动重建, gen={generation}"
                        )
                        self._spawn(self._reconnect_core(reason="listenKey_max_lifetime"))
                        return

                    if not await self._keep_alive(current_key):
                        logger.error(
                            f"[BinanceFuturesSub] listenKey 保活失败，重连, gen={generation}"
                        )
                        self._spawn(self._reconnect_core(reason="keep_alive_fail"))
                        return
                except asyncio.CancelledError:
                    return
                except Exception as e:
                    logger.exception(f"保活异常: {str(e)}")
                    await asyncio.sleep(self.KEEP_ALIVE_RETRY_INTERVAL)

        self._keep_alive_task = asyncio.create_task(keep_alive_loop())

    async def _before_reconnect(self, reason: str) -> None:
        if reason == "listenKey_max_lifetime":
            old_key = self._pending_listen_key
            self._pending_listen_key = None
            await self._delete_listen_key(old_key)

    async def _on_closing(self) -> None:
        self.listen_key = None
        self.listen_key_created_at = None
        self._pending_listen_key = None
