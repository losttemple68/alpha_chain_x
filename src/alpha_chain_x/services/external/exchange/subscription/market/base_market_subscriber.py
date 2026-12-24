# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Dict
from abc import ABC, abstractmethod


class BaseMarketSubscriber(ABC):
    """
    交易所行情订阅 抽象基类
    """
    @abstractmethod
    async def subscribe_market_data(self) -> bool:
        """启动行情订阅"""
        pass

    @abstractmethod
    async def subscribe_kline_data(self) -> bool:
        """启动合约K线订阅"""
        pass
        
    @abstractmethod
    async def get_subscription_info(self) -> Dict:
        """获取订阅状态(监控/日志使用)"""
        pass


