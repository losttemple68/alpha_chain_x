# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Any, Dict, Callable, Optional, Tuple

from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import (
    PlaceOrderRequest,
    PositionRiskQuery,
    TradeClientConfig,
)
from alpha_chain_x.services.external.exchange.trade.base_trader import BaseTrader
from alpha_chain_x.services.external.exchange.trade.binance.binance_future_trade import BinanceFutureTrader
from alpha_chain_x.services.external.exchange.trade.binance.binance_spot_trade import BinanceSpotTrader


class TradeService:
    EXCHANGE_TRADE: Dict[Tuple[Exchange, ProductType], type[BaseTrader]] = {
        (Exchange.BINANCE, ProductType.SPOT): BinanceSpotTrader,
        (Exchange.BINANCE, ProductType.USDT_FUTURES): BinanceFutureTrader,
    }

    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)

        return cls._instance

    def __init__(self):
        if hasattr(self, "_initialized"):
            return

        self._initialized = True
        self._traders: Dict[Tuple[str, ProductType], BaseTrader] = {}
        self._api_locks: Dict[Tuple[str, ProductType], asyncio.Lock] = {}

    def _get_lock(self, api_key: str, product_type: ProductType) -> asyncio.Lock:
        """安全获取或创建 api + product_type 维度锁"""
        key = (api_key, product_type)
        if key not in self._api_locks:
            self._api_locks[key] = asyncio.Lock()

        return self._api_locks[key]

    async def _remove_trader_and_lock(self, api_key: str, product_type: ProductType, dead_trader: BaseTrader):
        """原子清理 trader 和锁；仅在global_lock保护下执行"""
        key = (api_key, product_type)
        cached = self._traders.get(key)
        # 实例比对！只有缓存里是这个即将死亡的对象才删除，防止误删新trader
        if cached is dead_trader:
            self._traders.pop(key, None)
            self._api_locks.pop(key, None)
            logger.debug(f"已从缓存移除 trader key={key}")
        else:
            logger.debug(f"放弃清理，缓存已替换为新trader key={key}")

    async def create_trade(self, config: TradeClientConfig, callback: Callable) -> bool:
        """创建或复用交易客户端"""
        try:
            logger.debug(f"开始创建交易客户端: {config}")
            strategy_id = config.strategy_id
            exchange = config.exchange
            api_key = config.api_key
            product_type = config.product_type
            api_secret_encrypted = config.api_secret_encrypted
            if not all([exchange, api_key, api_secret_encrypted, strategy_id]):
                logger.error(f"配置缺失:{config}")
                return False

            trader_cls = self.EXCHANGE_TRADE.get((exchange, product_type))
            if not trader_cls:
                logger.error(f"[TradeManager] 不支持的交易所: {exchange} {product_type}")
                return False

            key = (api_key, product_type)
            async with self._get_lock(api_key, product_type):
                if key in self._traders:
                    trader = self._traders[key]
                    await trader.register_callback(strategy_id, callback)
                    logger.warning(f"Trader 已存在: {key}，直接复用")
                    return True

                trader = trader_cls(api_key=api_key, api_secret_encrypted=api_secret_encrypted)
                if not await trader.connect():
                    logger.error(f"连接失败: {api_key} {product_type}")
                    return False

                # 注册回调
                await trader.register_callback(strategy_id, callback)
                self._traders[key] = trader

            logger.info(f"创建成功: {key}")
            return True

        except Exception as e:
            logger.exception(f"create_trade 异常: {str(e)}")
            return False

    async def unregister_callback(
        self,
        api_key: str,
        strategy_id: str,
        product_type: ProductType = ProductType.USDT_FUTURES,
    ) -> bool:
        """取消策略回调"""
        if not api_key:
            logger.error("api_key 无效")
            return False

        logger.info(f"api_key:{api_key}, product_type:{product_type}, strategy_id:{strategy_id}")
        try:
            async with self._get_lock(api_key, product_type):
                key = (api_key, product_type)
                trader = self._traders.get(key)
                if not trader:
                    logger.warning(f"找不到 trader: {key}")
                    return False

                await trader.unregister_callback(strategy_id)
                logger.debug(f"取消回调成功: {key}")
                if trader.get_callback_count() == 0:
                    logger.info(f"该key无剩余回调，关闭交易客户端 key={key}")
                    await trader.close()
                    await self._remove_trader_and_lock(api_key, product_type, trader)

                return True
        except Exception as e:
            logger.exception(f"{str(e)}")
            return False

    async def place_order(self, request: PlaceOrderRequest) -> str:
        """统一下单入口，参数由 PlaceOrderRequest 强类型承载"""
        if not request.api_key:
            logger.error("api_key 不能为空")
            return ""

        try:
            key = (request.api_key, request.product_type)
            trader = self._traders.get(key)
            if not trader:
                logger.error(f"交易客户端未初始化: {key}")
                return ""

            order_id = await trader.place_order(
                symbol=request.symbol,
                side=request.side,
                position_side=request.position_side,
                order_type=request.order_type,
                quantity=request.quantity,
                strategy_id=request.strategy_id,
                price=request.price,
                client_order_id=request.client_order_id,
            )

            if order_id:
                logger.info(
                    f"✅ 下单成功 | {request.symbol} | {request.side} "
                    f"| 数量:{request.quantity} | 订单ID:{order_id}"
                )
            else:
                logger.error(f"❌ 下单失败 | {request.symbol} | {request.side}")

            return order_id or ""

        except Exception as e:
            logger.exception(f"下单异常: {e}")
            return ""

    async def cancel_order(
        self,
        api_key: str,
        symbol: str,
        order_id: str,
        strategy_id: str,
        product_type: ProductType = ProductType.USDT_FUTURES,
        new_client_order_id: Optional[str] = None  # 现货需要
    ) -> bool:
        """统一撤单入口，默认USDT合约"""
        if not api_key:
            logger.error("api_key 不能为空")
            return False

        try:
            async with self._get_lock(api_key, product_type):
                key = (api_key, product_type)
                trader = self._traders.get(key)
                if not trader:
                    logger.error(f"交易客户端未初始化: {key}")
                    return False

                success = await trader.cancel_order(symbol, order_id, strategy_id, new_client_order_id)
                if success:
                    logger.info(f"✅ 撤单成功 | {symbol} | 订单ID:{order_id}")
                else:
                    logger.error(f"❌ 撤单失败 | {symbol} | 订单ID:{order_id}")

                return success

        except Exception as e:
            logger.exception(f"撤单异常: {str(e)}")
            return False

    async def get_position_risk(
        self,
        req: PositionRiskQuery,
        timeout: float = 5.0,
    ) -> Optional[Any]:
        if not req.api_key:
            logger.error("position_risk: api_key 不能为空")
            return None

        try:
            async with self._get_lock(req.api_key, req.product_type):
                key = (req.api_key, req.product_type)
                trader = self._traders.get(key)
                if not trader:
                    logger.error(f" 交易客户端未初始化 key={key}")
                    return None

                result = await asyncio.wait_for(
                    trader.get_position_risk(req.strategy_id, req.symbol),
                    timeout=timeout,
                )
                return result
        except asyncio.TimeoutError:
            logger.error(f"调用超时 key={(req.api_key, req.product_type)}")
            return None
        except Exception as e:
            logger.exception(f"异常 key={(req.api_key, req.product_type)} err={str(e)}")
            return None

    async def disconnect_all(self) -> bool:
        traders_snapshot = dict(self._traders)
        if not traders_snapshot:
            logger.info("disconnect_all: 无活跃 trader，无需清理")
            return True

        logger.info(f"disconnect_all: 开始关闭 {len(traders_snapshot)} 个 trader")
        all_ok = True

        for key, trader in traders_snapshot.items():
            try:
                await trader.close()
                logger.debug(f"disconnect_all: trader 已关闭 key={key}")
            except Exception as e:
                all_ok = False
                logger.exception(f"disconnect_all: 关闭 trader 失败 key={key} err={str(e)}")

        # 无论 close 成功与否，缓存都不应再保留失效对象
        self._traders.clear()
        self._api_locks.clear()
        logger.info("disconnect_all: 所有 trader 缓存与锁已清空")

        return all_ok