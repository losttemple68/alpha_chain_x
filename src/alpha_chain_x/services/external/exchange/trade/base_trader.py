# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Callable, Optional

from alpha_chain_x.models.enums.order_enum import OrderType, OrderSide
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.utils.auth.password_handler import password_handler


class BaseTrader(ABC):
    """
    交易所交易客户端 抽象基类
    """

    def __init__(
        self,
        api_key: str,
        api_secret_encrypted: str,
        passphrase_encrypted: Optional[str] = None,
        **kwargs
    ):
        self.api_key = api_key
        self.api_secret_encrypted = api_secret_encrypted
        self.passphrase_encrypted = passphrase_encrypted

    @property
    def api_secret(self):
        # 在这里统一解密
        return password_handler.decrypt(ciphertext=self.api_secret_encrypted)

    @property
    def passphrase(self):
        if self.passphrase_encrypted:
            return password_handler.decrypt(self.passphrase_encrypted)

        return None

    @abstractmethod
    async def connect(self) -> bool:
        """连接 WS"""
        pass

    @abstractmethod
    async def close(self) -> None:
        """关闭连接"""
        pass

    @abstractmethod
    async def register_callback(self, strategy_id: str, callback: Callable) -> bool:
        """注册策略回调"""
        pass

    @abstractmethod
    async def unregister_callback(self, strategy_id: str) -> bool:
        """注销回调（自动清理）"""
        pass

    @abstractmethod
    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        position_side: PositionSide,
        order_type: OrderType,
        quantity: Decimal,
        strategy_id: str,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None
    ) -> str:
        """下单"""
        pass

    @abstractmethod
    async def cancel_order(
        self,
        symbol: str,
        order_id: str,
        strategy_id: str,
        new_client_order_id: Optional[str] = None
    ) -> bool:
        """取消订单"""
        pass

    @abstractmethod
    async def get_position_risk(
        self,
        strategy_id: str,
        symbol: Optional[str] = None
    ) -> str:
        """获取持仓风险"""
        pass
