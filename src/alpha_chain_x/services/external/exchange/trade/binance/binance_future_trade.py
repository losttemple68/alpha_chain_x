# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import time
import uuid
from decimal import Decimal
from typing import Dict, Optional, Any

from alpha_chain_x.models.enums.binance_enum import BinanceAPIMethod, BinanceStreamUrl, BinanceWsStatus
from alpha_chain_x.models.enums.order_enum import OrderType, OrderSide
from alpha_chain_x.models.enums.exchange_enum import PositionSide, WsMethodCommon
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import BinancePositionRisk
from alpha_chain_x.models.pydantic_models.internal.exchange.order import WsMessageResponse
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from .base_binance_ws_trader import BaseBinanceWsTrader


class BinanceFutureTrader(BaseBinanceWsTrader):
    """币安 USDT 合约 WS-API"""

    @property
    def ws_url(self) -> str:
        base_url = f"{BinanceStreamUrl.BASE_WS_URL}/ws-fapi/v1"
        return base_url

    async def get_binance_server_time(self) -> int:
        try:
            async with self._http_session.get("https://fapi.binance.com/fapi/v1/time") as r:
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
                    logger.warning(f"合约无对应请求ID: {request_id}")
                    return
                strategy_id, method = info

            resp_method: WsMethodCommon | None = None
            resp_data: Any = None
            error_info: Optional[Dict[str, Any]] = None

            if status != BinanceWsStatus.SUCCESS.value:
                logger.error(f"合约WS接口异常 data={data}")
                resp_method = WsMethodCommon.ERROR
                error_info = data
            else:
                result_data = data.get("result", [])
                if method == BinanceAPIMethod.ACCOUNT_POSITION:
                    pos_list = [BinancePositionRisk(**item).to_general() for item in result_data]
                    resp_method = WsMethodCommon.ACCOUNT_POSITION
                    resp_data = pos_list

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
            logger.exception(f"合约业务响应处理异常: {e}")

    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: Decimal,
        position_side: PositionSide,
        strategy_id: str,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None
    ) -> str:
        if order_type == OrderType.LIMIT and price is None:
            logger.error("限价单必须传价格")
            return ""
        if quantity <= 0:
            logger.error(f"下单数量必须大于0 | quantity={quantity}")
            return ""

        client_order_id = client_order_id or f"ao_{uuid.uuid4()}"
        params = {
            "symbol": symbol,
            "side": side.value,
            "type": order_type.value,
            "quantity": str(quantity),
            "newClientOrderId": client_order_id,
            "positionSide": position_side.value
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
            logger.error(f"合约撤单参数错误 | symbol={symbol} order_id={order_id}")
            return False
        params = {"symbol": symbol, "orderId": order_id}
        try:
            request_id = await self.send_request(BinanceAPIMethod.ORDER_CANCEL, params, strategy_id)
            if not request_id:
                logger.error(f"合约撤单请求发送失败 | symbol={symbol} order_id={order_id}")
                return False
            logger.info(f"合约撤单请求已发送 | symbol={symbol} order_id={order_id}")
            return True
        except Exception as e:
            logger.exception(f"合约撤单异常 | symbol={symbol} order_id={order_id} err={str(e)}")
            return False

    async def get_position_risk(
        self,
        strategy_id: str,
        symbol: Optional[str] = None
    ) -> str:
        params = {"symbol": symbol} if symbol else {}
        return await self.send_request(BinanceAPIMethod.ACCOUNT_POSITION, params, strategy_id)
