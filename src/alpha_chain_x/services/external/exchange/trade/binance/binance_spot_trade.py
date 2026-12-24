# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import time
import uuid
from decimal import Decimal
from typing import Dict, Optional, Any

from alpha_chain_x.models.enums.binance_enum import BinanceAPIMethod, BinanceStreamUrl, BinanceWsStatus
from alpha_chain_x.models.enums.order_enum import OrderType, OrderSide
from alpha_chain_x.models.enums.exchange_enum import PositionSide, WsMethodCommon
from alpha_chain_x.models.pydantic_models.internal.exchange.order import WsMessageResponse
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from .base_binance_ws_trader import BaseBinanceWsTrader


class BinanceSpotTrader(BaseBinanceWsTrader):
    """币安现货 WS-API v3"""

    @property
    def ws_url(self) -> str:
        return BinanceStreamUrl.WS_SPOT_API

    async def get_binance_server_time(self) -> int:
        try:
            async with self._http_session.get("https://api.binance.com/api/v3/time") as r:
                return (await r.json())["serverTime"]
        except Exception:
            return int(time.time() * 1000)

    async def _handle_business_response(self, data: Dict[str, Any]) -> None:
        try:
            status = data.get("status")
            request_id = data.get("id")
            if not request_id:
                return

            async with self.lock:
                info = self.request_id_map.pop(request_id, None)
                if not info:
                    logger.warning(f"现货无对应请求ID: {request_id}")
                    return
                strategy_id, method = info

            resp_method: WsMethodCommon | None = None
            resp_data: Any = None
            error_info: Optional[Dict[str, Any]] = None

            if status != BinanceWsStatus.SUCCESS.value:
                logger.error(f"现货WS接口异常 data={data}")
                resp_method = WsMethodCommon.ERROR
                error_info = data
            else:
                logger.debug(f"现货WS接口正常 data={data}")
                # result_data = data.get("result")
                # if method == BinanceAPIMethod.ACCOUNT_SPOT:
                #     resp_method = WsMethodCommon.ACCOUNT_SPOT
                #     resp_data = result_data

            if not resp_method:
                return

            response = WsMessageResponse(
                method=resp_method,
                strategy_id=strategy_id,
                data=resp_data,
                error=error_info
            )
            async with self.lock:
                callback = self.strategy_callbacks.get(strategy_id)
            if callback:
                await callback(response)
        except Exception as e:
            logger.exception(f"现货业务响应处理异常: {e}")

    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        position_side: PositionSide, # 兼容，这里只能是多单
        order_type: OrderType,
        quantity: Decimal,
        strategy_id: str,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None
    ) -> str:
        logger.info(f"现货下单开始 | symbol={symbol} side={side} order_type={order_type} quantity={quantity}")
        if order_type == OrderType.LIMIT and price is None:
            logger.error("现货限价单必须传价格")
            return ""
        if quantity <= 0:
            logger.error(f"现货下单数量必须大于0 | quantity={quantity}")
            return ""

        client_order_id = client_order_id or f"spot_{uuid.uuid4()}"
        params = {
            "symbol": symbol,
            "side": side.value,
            "type": order_type.value,
            "quantity": str(quantity),
            "newClientOrderId": client_order_id
        }
        if order_type == OrderType.LIMIT:
            params["timeInForce"] = "GTC"
            params["price"] = str(price)

        await self.send_request(BinanceAPIMethod.ORDER_PLACE, params, strategy_id)
        return client_order_id

    async def cancel_order(
        self,
        symbol: str,
        order_id: str,
        strategy_id: str,
        new_client_order_id: Optional[str] = None
    ) -> bool:
        if not symbol or not order_id:
            logger.error(f"现货撤单参数错误 | symbol={symbol} order_id={order_id}")
            return False
        params = {"symbol": symbol, "orderId": order_id, "newClientOrderId": new_client_order_id}
        try:
            request_id = await self.send_request(BinanceAPIMethod.ORDER_CANCEL, params, strategy_id)
            if not request_id:
                logger.error(f"现货撤单请求发送失败 | symbol={symbol} order_id={order_id}")
                return False
            logger.info(f"现货撤单请求已发送 | symbol={symbol} order_id={order_id}")
            return True
        except Exception as e:
            logger.exception(f"现货撤单异常 | symbol={symbol} order_id={order_id} err={str(e)}")
            return False

    async def get_position_risk(
        self,
        strategy_id: str,
        symbol: Optional[str] = None
    ) -> str:
        pass