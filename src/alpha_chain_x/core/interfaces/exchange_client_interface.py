# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional, Dict, List
from abc import ABC, abstractmethod
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.backtest_enum import KlineInterval


class IExchangeClient(ABC):
    @abstractmethod
    async def fetch_account_info(self) -> Optional[Dict]:
        pass

    @abstractmethod
    async def get_position_side_mode(
        self,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        pass

    @abstractmethod
    async def get_exchange_info(
        self,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        pass

    @abstractmethod
    async def get_klines(
        self,
        symbol: str,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        limit: Optional[int] = 1000,
        interval: KlineInterval = KlineInterval.M1,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[List[List]]:
        pass

    async def get_fee_rate(
        self,
        symbol: str,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        pass

    @abstractmethod
    async def get_funding_rate_history(
        self,
        symbol: Optional[str] = None,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        pass

    async def get_funding_rate(
        self,
        symbol: str,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[Dict]:
        pass
