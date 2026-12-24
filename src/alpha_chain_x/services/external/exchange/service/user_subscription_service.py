# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Any, Callable, Dict, Optional, Tuple, Type

from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import CreateSubscriptionConfig
from alpha_chain_x.services.external.exchange.subscription.account.binance.binance_futures_account_subscriber import BinanceFuturesAccountSubscriber
from alpha_chain_x.services.external.exchange.subscription.account.binance.binance_spot_account_subscriber import BinanceSpotAccountSubscriber


class UserSubscriptionService:
    """
    用户私有数据流订阅服务（单例）
    """
    _instance: Optional["UserSubscriptionService"] = None

    # 交易所 + 产品类型 -> 订阅器实现类
    SUBSCRIBER_CLASS_MAP: Dict[Tuple[Exchange, ProductType], Type] = {
        (Exchange.BINANCE, ProductType.USDT_FUTURES): BinanceFuturesAccountSubscriber,
        (Exchange.BINANCE, ProductType.SPOT): BinanceSpotAccountSubscriber,
    }

    def __new__(cls, *args: Any, **kwargs: Any) -> "UserSubscriptionService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if hasattr(self, "_initialized"):
            return

        self._user_subs: Dict[Tuple[str, ProductType], Any] = {}
        self._lock = asyncio.Lock()
        self._initialized = True

    async def create_subscription(
            self,
            config: CreateSubscriptionConfig,
            callback: Callable
    ) -> bool:
        """创建/复用用户数据流订阅，注册业务回调"""
        try:
            exchange: Exchange = Exchange(config.exchange)
            api_key = config.api_key
            product_type = config.product_type

            sub_key = (api_key, product_type)
            async with self._lock:
                if sub_key in self._user_subs:
                    sub = self._user_subs[sub_key]
                    await sub.subscribe_user_data(callback, config.strategy_id)
                    logger.debug(
                        f"复用已有用户订阅，追加回调 strategy_id={config.strategy_id}, "
                        f"api_key={api_key}, product={product_type}"
                    )
                    return True

                sub_cls = self.SUBSCRIBER_CLASS_MAP.get((exchange, product_type))
                if not sub_cls:
                    logger.error(f"不支持的订阅组合：exchange={exchange}, product={product_type}")
                    return False

                api_secret_encrypted = config.api_secret_encrypted
                if product_type == ProductType.SPOT and not api_secret_encrypted:
                    logger.error(f"SPOT 订阅缺少 api_secret，无法签名 api_key={api_key}")
                    return False

                sub_instance = sub_cls(api_key=api_key, api_secret_encrypted=api_secret_encrypted)
                ok = await sub_instance.subscribe_user_data(callback, config.strategy_id)
                if not ok:
                    logger.error(
                        f"新建订阅实例后 subscribe_user_data 失败 "
                        f"api_key={api_key}, product={product_type}"
                    )
                    try:
                        await sub_instance.disconnect()
                    except Exception:
                        pass
                    return False

                self._user_subs[sub_key] = sub_instance
                logger.info(
                    f"新建用户订阅成功：api_key={api_key}, product={product_type}, "
                    f"strategy_id={config.strategy_id}"
                )
                return True

        except Exception as e:
            logger.exception(f"create_subscription 异常:{str(e)}")
            return False

    async def unregister_callback(self, api_key: str, product_type: ProductType, strategy_id: str) -> bool:
        try:
            logger.debug(
                f"unregister_callback strategy_id={strategy_id}, "
                f"api_key={api_key}, product={product_type}"
            )
            sub_key = (api_key, product_type)
            async with self._lock:
                sub = self._user_subs.get(sub_key)
                if not sub:
                    logger.warning(
                        f"unregister_callback 订阅不存在：api_key={api_key}, product={product_type}"
                    )
                    return False

                ok = await sub.unsubscribe_user_data(strategy_id)
                if not ok:
                    logger.warning(
                        f"移除回调失败 api_key={api_key}, product={product_type}, "
                        f"strategy_id={strategy_id}"
                    )
                    return False

                logger.debug(f"回调已移除：{strategy_id}")

                if sub.get_callback_count() == 0:
                    logger.info(
                        f"该(api_key, product_type)无剩余回调，关闭订阅连接 "
                        f"api_key={api_key}, product={product_type}"
                    )
                    await sub.disconnect()
                    self._user_subs.pop(sub_key, None)

                return True

        except Exception as e:
            logger.exception(f"unregister_callback 异常：{e}")
            return False

    async def shutdown(self) -> None:
        logger.info(f"UserSubscriptionService shutting down, subs={len(self._user_subs)}")
        async with self._lock:
            subs = list(self._user_subs.items())
            self._user_subs.clear()

        for sub_key, sub in subs:
            api_key, product_type = sub_key
            try:
                await sub.disconnect()
                logger.debug(f"已关闭用户订阅连接 api_key={api_key}, product={product_type}")
            except Exception as e:
                logger.exception(
                    f"关闭用户订阅连接异常 api_key={api_key}, product={product_type}: {e}"
                )

        logger.info("UserSubscriptionService shutdown 完成")