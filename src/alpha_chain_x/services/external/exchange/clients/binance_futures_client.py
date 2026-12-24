# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Dict, Optional, List
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.binance_enum import BinanceStreamUrl
from alpha_chain_x.services.external.exchange.exchange_constants import KLINE_MAX_PAGE_LIMIT
from .exchange_base_client import ExchangeBaseClient
from alpha_chain_x.core.interfaces.exchange_client_interface import IExchangeClient
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class BinanceFutureClient(ExchangeBaseClient, IExchangeClient):
    """币安合约客户端"""

    BASE_USDT_FUTURES_URL = BinanceStreamUrl.BASE_UF_REST_URL
    RECV_WINDOW = 5000

    def __init__(self, api_key: Optional[str], api_secret_encrypted: Optional[str]):
        super().__init__(api_key, api_secret_encrypted)

    # ==================== 公共工具：只写一次 ====================
    def _get_usdt_futures_url(self, endpoint: str) -> str:
        """统一处理：只支持 USDT 合约，否则返回 None"""
        return self.BASE_USDT_FUTURES_URL + endpoint

    # ==================== 签名请求 ====================
    async def _signed_request(self, method: str, url: str, params: Optional[Dict] = None) -> Optional[Dict]:
        if params is None:
            params = {}

        params.update({
            'timestamp': self._get_timestamp(),
            'recvWindow': self.RECV_WINDOW
        })

        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        signature = self._sign_data(query_string)

        signed_params = {**params, 'signature': signature}
        headers = {'X-MBX-APIKEY': self.api_key}

        logger.debug(f'发送请求: {method} {url}')
        return await self._make_request(method, url, params=signed_params, headers=headers)

    # ==================== 业务接口 ====================
    async def fetch_account_info(self) -> Optional[Dict]:
        url = self._get_usdt_futures_url("/fapi/v3/account")
        return await self._signed_request("GET", url)

    async def get_klines(
        self,
        symbol: str,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        limit: Optional[int] = KLINE_MAX_PAGE_LIMIT,
        interval: KlineInterval = KlineInterval.M1,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[List[List]]:
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/klines")
        params = {
            "symbol": symbol,
            "interval": interval,
        }
        if start_time:
            params["startTime"] = start_time
        if end_time:
            params["endTime"] = end_time
        if limit:
            params["limit"] = limit

        return await self._make_request("GET", url, params)

    async def get_position_side_mode(self, product_type: ProductType = ProductType.USDT_FUTURES) -> Optional[Dict]:
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/positionSide/dual")
        return await self._signed_request("GET", url)

    async def get_exchange_info(self, product_type: ProductType = ProductType.USDT_FUTURES) -> Optional[Dict]:
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/exchangeInfo")
        return await self._make_request("GET", url)

    async def get_fee_rate(self, symbol: str, product_type: ProductType = ProductType.USDT_FUTURES) -> Optional[Dict]:
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/commissionRate")
        return await self._make_request("GET", url, {"symbol": symbol})

    async def get_funding_rate_history(
        self, 
        symbol: Optional[str] = None, 
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        """查询资金费率历史"""
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/fundingRate")
        return await self._make_request("GET", url, {"symbol": symbol})

    async def get_funding_rate(
        self, 
        symbol: str, 
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        """获取溢价指数与标记价格"""
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/premiumIndex")
        return await self._make_request("GET", url, {"symbol": symbol})

    async def get_order_history(
        self,
        symbol: str,
        order_id: Optional[str] = None,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        limit: Optional[int] = None,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[List[Dict]]:
        """查询合约历史订单"""
        if product_type != ProductType.USDT_FUTURES:
            logger.info("暂不支持该产品类型")
            return None

        url = self._get_usdt_futures_url("/fapi/v1/allOrders")
        params = {
            "symbol": symbol,
        }
        if order_id:
            params["orderId"] = order_id
        if start_time:
            params["startTime"] = start_time
        if end_time:
            params["endTime"] = end_time
        if limit:
            params["limit"] = limit

        logger.debug(f'发送请求: GET {url} {params}')
        return await self._signed_request("GET", url, params)
