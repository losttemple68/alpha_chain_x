# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Dict, List, Optional
from alpha_chain_x.config.settings import settings
import redis.asyncio as redis
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.logger_factory import market_logger
from alpha_chain_x.models.enums.common import RedisDB
from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType, Symbol
from alpha_chain_x.models.pydantic_models.internal.exchange.market import ExchangeAccountConfig
from alpha_chain_x.services.external.exchange.service.exchange_account_service import ExchangeAccountService
from alpha_chain_x.services.external.exchange.service.market_subscription_service import MarketSubscriptionService
from alpha_chain_x.utils.common_utils import enum_values


class MarketDataWorker:
    """多交易所行情数据常驻工作进程"""
    FUNDING_RATE_CACHE_EXPIRE_TIME = 60 * 60 * 24
    FUNDING_RATE_INTERVAL = 600
    def __init__(self):
        self.subscription_service = MarketSubscriptionService()

        # ====================== 核心配置：多交易所 ======================
        self.EXCHANGES_PRODUCTS = {
            Exchange.BINANCE: [ProductType.USDT_FUTURES, ProductType.SPOT]
        }

        # ====================== 统一交易对模板 ======================
        self.SYMBOLS: List[str] = enum_values(Symbol)
        market_logger.info(f"订阅交易对: {self.SYMBOLS}")
        # ====================== 资金费率轮询配置 ======================
        self.account_services: Dict[Exchange, ExchangeAccountService] = self._init_all_account_services()
        self._redis_client: Optional[redis.Redis] = None

    def _init_all_account_services(self) -> Dict[Exchange, ExchangeAccountService]:
        service_map = {}

        for exchange in self.EXCHANGES_PRODUCTS.keys():
            try:
                # ====================== 每个交易所独立配置 ======================
                config = self._get_exchange_account_config(exchange)
                service = ExchangeAccountService(config)
                service_map[exchange] = service
                market_logger.info(f"✅ [{exchange}] 账户服务初始化完成")
            except Exception as e:
                market_logger.error(f"❌ [{exchange}] 账户服务初始化失败: {e}")

        return service_map

    async def _get_redis(self) -> Optional[redis.Redis]:
        if self._redis_client:
            return self._redis_client
        try:
            self._redis_client = await get_redis_client(RedisDB.MARKET)
            return self._redis_client

        except Exception:
            return None

    def _get_exchange_account_config(self, exchange: Exchange) -> ExchangeAccountConfig:
        config_map = {
            Exchange.BINANCE: ExchangeAccountConfig(
                exchange=exchange,
                api_key=settings.BINANCE_API_KEY,
                api_secret_encrypted="",
                passphrase_encrypted=None,
            ),
        }

        if exchange not in config_map:
            raise ValueError(f"未配置 {exchange} 的账户信息")

        return config_map[exchange]

    async def start_all_exchanges(self):
        """启动所有交易所的行情订阅 + K线订阅"""
        market_logger.info("=" * 60)
        market_logger.info("🚀 启动【多交易所】行情数据工作进程")
        market_logger.info(f"订阅交易对: {self.SYMBOLS}")
        market_logger.info("=" * 60)

        # 启动资金费率任务（先启动，不等待）
        funding_task = asyncio.create_task(self._polling_funding_rate_task())
        market_logger.info("✅ 资金费率轮询任务已启动")

        # 启动行情订阅
        tasks = []
        for exchange, product_types in self.EXCHANGES_PRODUCTS.items():
            for product_type in product_types:
                tasks.append(
                    self._subscribe_all(
                        exchange=exchange,
                        product_type=product_type
                    )
                )

        # 批量执行订阅
        await asyncio.gather(*tasks)
        market_logger.info("✅ 所有交易所订阅完成，进程常驻")

        # 永久挂起
        try:
            await asyncio.Future()
        finally:
            funding_task.cancel()
            await funding_task

    async def _polling_funding_rate_task(self):
        market_logger.info(f"🔄 多交易所资金费率轮询启动，间隔 {self.FUNDING_RATE_INTERVAL}s")
        while True:
            try:
                tasks = []
                for exchange, product_types in self.EXCHANGES_PRODUCTS.items():
                    for product_type in product_types:
                        # 现货直接跳过资金费率
                        if product_type != ProductType.USDT_FUTURES:
                            continue
                        for symbol in self.SYMBOLS:
                            tasks.append(
                                self._update_single_symbol_funding(exchange, symbol, product_type)
                            )
                await asyncio.gather(*tasks)
            except Exception as e:
                market_logger.exception(f"💥 资金费率轮询异常: {str(e)}")
            await asyncio.sleep(self.FUNDING_RATE_INTERVAL)

    async def _update_single_symbol_funding(self, exchange: Exchange, symbol: str, product_type: ProductType):
        try:
            service = self.account_services.get(exchange)
            if not service:
                return
            funding_data = await service.get_funding_rate(
                symbol=symbol,
                product_type=product_type
            )
            if funding_data:
                redis_key = RedisKeyPatterns.MARKET_DATA["FRE_RATE"].format(
                    exchange=exchange.value,
                    product_type=product_type.value,
                    symbol=symbol
                )
                redis_client = await self._get_redis()
                if not redis_client:
                    market_logger.error(f"获取Redis客户端失败")
                    return
                await redis_client.set(
                    redis_key,
                    funding_data.model_dump_json(),
                    ex=self.FUNDING_RATE_CACHE_EXPIRE_TIME
                )
                market_logger.debug(f"[{exchange}][{product_type}][{symbol}] 资金费率: {funding_data}")
        except Exception as e:
            market_logger.warning(f"[{exchange}][{product_type}][{symbol}] 更新失败: {str(e)}")

    async def _subscribe_all(self, exchange: Exchange, product_type: ProductType):
        try:
            market_logger.info(f"\n📌 开始订阅 => {exchange} | {product_type}")
            # 1. 订阅行情 Ticker
            ticker_ok = await self.subscription_service.subscribe_futures_ticker(
                exchange=exchange,
                product_type=product_type,
                symbols=self.SYMBOLS
            )
            if ticker_ok:
                market_logger.info(f"✅ {exchange} {product_type} Ticker 订阅成功")
            else:
                market_logger.error(f"❌ {exchange} {product_type} Ticker 订阅失败")

            # 2. 只有合约才订阅 continuousKline，现货跳过
            if product_type == ProductType.USDT_FUTURES:
                kline_ok = await self.subscription_service.subscribe_futures_kline(
                    exchange=exchange,
                    product_type=product_type,
                    symbols=self.SYMBOLS
                )
                if kline_ok:
                    market_logger.info(f"✅ {exchange} {product_type} K线 订阅成功")
                else:
                    market_logger.error(f"❌ {exchange} {product_type} K线 订阅失败")
            else:
                market_logger.info(f"ℹ️ {exchange} {product_type} 跳过连续K线订阅（现货无continuousKline）")
        except Exception as e:
            market_logger.exception(f"💥 {exchange} 订阅异常: {str(e)}")


async def main():
    worker = MarketDataWorker()
    try:
        print("🚀 启动【多交易所】行情数据工作进程")
        market_logger.info("🚀 启动【多交易所】行情数据工作进程")
        await worker.start_all_exchanges()
    except KeyboardInterrupt:
        market_logger.info("\n🛑 多交易所行情进程已手动停止")
    except Exception as e:
        market_logger.exception(f"💥 进程异常退出: {str(e)}")


if __name__ == "__main__":
    asyncio.run(main())