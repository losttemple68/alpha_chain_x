# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
from typing import Optional, Dict, List, Type
from alpha_chain_x.models.enums.common import CacheTTL
from alpha_chain_x.models.pydantic_models.internal.exchange.market import (
    ExchangeAccountConfig, ExchangeSymbolInfo, FeeRate,
    FundingRateHistory, AccountBalanceDTO, UniversalFundingRate
)
from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType, PositionMode
from alpha_chain_x.services.external.exchange.clients.binance_futures_client import BinanceFutureClient
from alpha_chain_x.services.external.exchange.clients.binance_spot_client import BinanceSpotClient

from alpha_chain_x.core.interfaces.exchange_client_interface import IExchangeClient
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.external.exchange.data_adapters.binance.binance_futures_transformer import BinanceFuturesTransformer
from alpha_chain_x.services.external.exchange.data_adapters.binance.binance_spot_transformer import BinanceSpotTransformer


class ExchangeAccountService:
    """交易所账户服务"""
    EXCHANGE_ADAPTERS: Dict[Exchange, Dict[ProductType, Type[IExchangeClient]]] = {
        Exchange.BINANCE: {
            ProductType.USDT_FUTURES: BinanceFutureClient,
            ProductType.SPOT: BinanceSpotClient,
        }
    }
    EXCHANGE_TRANSFORMER_MAP: Dict[Exchange, Dict[ProductType, Type[any]]] = {
        Exchange.BINANCE: {
            ProductType.USDT_FUTURES: BinanceFuturesTransformer,
            ProductType.SPOT: BinanceSpotTransformer,
        }
    }

    def __init__(self, config: ExchangeAccountConfig):
        self.config = config
        self._client_cache: Dict[ProductType, IExchangeClient] = {}

    def _assert_is_futures(self, product_type: ProductType) -> bool:
        """校验：仅USDT合约放行，现货直接拦截"""
        if product_type != ProductType.USDT_FUTURES:
            logger.warning(f"当前产品类型 {product_type} 不支持该合约专属接口")
            return False
        return True

    async def fetch_account_info(self, product_type: ProductType) -> Optional[AccountBalanceDTO]:
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None
            result = await client.fetch_account_info()
            logger.debug(f"获取交易所账户信息: {result}")
            return transformer_cls.transform_account(result)
        except Exception as e:
            logger.exception(f"fetch_account_info 异常:{e}")
            return None

    async def get_position_side_mode(
        self,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[PositionMode]:
        """获取持仓模式(仅合约有效)"""
        if not self._assert_is_futures(product_type):
            return None
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None
            result = await client.get_position_side_mode(product_type=product_type)
            return transformer_cls.transform_position_side_mode(result)
        except Exception as e:
            logger.exception(f"get_position_side_mode 异常:{e}")
            return None

    async def get_exchange_info(
        self,
        symbol: str,
        product_type: ProductType,
    ) -> Optional[ExchangeSymbolInfo]:
        """
        获取指定交易对交易所元数据
        :param symbol: 交易对，例 BTCUSDT
        :param product_type: 产品类型
        :return: ExchangeSymbolInfo / None
        """
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None
            result = await client.get_exchange_info(product_type=product_type)
            data = transformer_cls.transform_exchange_info(result, target_symbol=symbol)
            logger.debug(f"获取交易所信息:{product_type} {data}")
            return data
        except Exception as e:
            logger.exception(f"get_exchange_info 异常:{e}")
            return None

    async def get_fee_rate(
        self,
        symbol: str,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[FeeRate]:
        """获取手续费率"""
        redis_client = await get_redis_client()
        redis_key = RedisKeyPatterns.MARKET_DATA["FEE_RATE"].format(
            exchange=self.config.exchange,
            symbol=symbol
        )

        cached_data = await redis_client.get(redis_key)
        if cached_data:
            try:
                return FeeRate(**json.loads(cached_data))
            except Exception as e:
                logger.warning(f"费率缓存解析失败: {e}")
                await redis_client.delete(redis_key)

        client = self._get_client(product_type)
        if not client:
            return None
        transformer_cls = self._get_transformer(product_type)
        if not transformer_cls:
            return None

        raw_result = await client.get_fee_rate(symbol, product_type)
        if not raw_result:
            logger.error(f"获取[{symbol}]费率失败: 接口返回空")
            return None

        fee_rate = transformer_cls.transform_fee_rate(raw_result)
        if not fee_rate:
            logger.error(f"转换[{symbol}]费率失败")
            return None

        await redis_client.set(
            name=redis_key,
            value=fee_rate.model_dump_json(),
            ex=CacheTTL.ONE_WEEK.value
        )
        logger.info(f"[{symbol}] 费率已更新: maker={fee_rate.maker}, taker={fee_rate.taker}")
        return fee_rate

    async def get_funding_rate_history(
        self,
        symbol: str,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[FundingRateHistory]:
        """获取资金费率历史（合约专属）"""
        if not self._assert_is_futures(product_type):
            return None
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None
            raw_list = await client.get_funding_rate_history(symbol=symbol, product_type=product_type)
            if not raw_list or not isinstance(raw_list, list):
                logger.warning(f"交易所返回资金费率列表为空: {symbol}")
                return None
            return transformer_cls.batch_transform_funding_rate(raw_list)
        except Exception as e:
            logger.exception(f"get_funding_rate_history 异常:{e}")
            return None

    async def get_funding_rate(
        self,
        symbol: str,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[UniversalFundingRate]:
        """获取溢价指数/标记价格（合约专属）"""
        if not self._assert_is_futures(product_type):
            return None
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None
            premium_index = await client.get_funding_rate(symbol, product_type)
            return transformer_cls.transform_funding_rate(premium_index)
        except Exception as e:
            logger.exception(f"get_funding_rate 异常:{e}")
            return None

    async def get_order_history(
        self,
        symbol: str,
        order_id: Optional[str] = None,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        limit: Optional[int] = None,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[List[Dict]]:
        """获取订单历史"""
        try:
            client = self._get_client(product_type)
            if not client:
                return None
            result = await client.get_order_history(
                symbol=symbol,
                order_id=order_id,
                start_time=start_time,
                end_time=end_time,
                limit=limit,
                product_type=product_type
            )
            logger.debug(f"获取订单历史: {result}")
            return result
        except Exception as e:
            logger.exception(f"get_order_history 异常:{e}")
            return None

    def _get_client(self, product_type: ProductType) -> Optional[IExchangeClient]:
        """内部：根据product_type获取/懒加载客户端实例，统一入口"""
        exchange_map = self.EXCHANGE_ADAPTERS.get(self.config.exchange)
        if not exchange_map:
            logger.warning(f"交易所 {self.config.exchange} 未配置适配器")
            return None

        client_cls = exchange_map.get(product_type)
        if not client_cls:
            logger.warning(f"交易所 {self.config.exchange} 不支持产品类型: {product_type}")
            return None

        if product_type not in self._client_cache:
            self._client_cache[product_type] = client_cls(
                api_key=self.config.api_key,
                api_secret_encrypted=self.config.api_secret_encrypted
            )
        return self._client_cache[product_type]

    def _get_transformer(self, product_type: ProductType) -> Optional[Type[any]]:
        """根据当前交易所 + 产品类型获取对应的转换器类"""
        exchange_cfg = self.EXCHANGE_TRANSFORMER_MAP.get(self.config.exchange)
        if exchange_cfg is None:
            logger.warning(f"交易所【{self.config.exchange}】没有配置转换器映射")
            return None

        transformer_cls = exchange_cfg.get(product_type)
        if transformer_cls is None:
            logger.warning(f"交易所【{self.config.exchange}】产品类型【{product_type}】无匹配转换器")
            return None

        return transformer_cls
