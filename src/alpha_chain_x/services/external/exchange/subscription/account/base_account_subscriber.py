# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Callable, Any, Awaitable
from abc import ABC, abstractmethod

class BaseAccountSubscriber(ABC):
    """
    交易所账户数据订阅 抽象基类
    负责：订单推送、持仓推送、资产推送
    """
    @abstractmethod
    async def subscribe_user_data(self, callback: Callable[[Any], Awaitable[None]]) -> bool:
        """订阅用户数据（订单/持仓/资产）"""
        pass

    @abstractmethod
    async def unsubscribe_user_data(self, callback: Callable[[Any], Awaitable[None]]) -> bool:
        """取消订阅"""
        pass