# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Protocol, Dict, List, Optional, Any

from alpha_chain_x.models.pydantic_models.internal.exchange.market import (
    AccountBalanceDTO,
    ExchangeSymbolInfo,
    Kline,
    FeeRate,
    FundingRateHistory,
    UniversalFundingRate,
)
from alpha_chain_x.models.enums.exchange_enum import PositionMode


class AccountTransformProtocol(Protocol):
    @classmethod
    def transform_account(cls, account: Optional[Dict]) -> Optional[AccountBalanceDTO]:
        ...


class ExchangeInfoTransformProtocol(Protocol):
    @classmethod
    def transform_exchange_info(
        cls, data: Optional[Dict], target_symbol: str
    ) -> Optional[ExchangeSymbolInfo]:
        ...


class PositionModeTransformProtocol(Protocol):
    @classmethod
    def transform_position_side_mode(cls, data: Optional[Dict]) -> Optional[PositionMode]:
        ...


class KlineTransformProtocol(Protocol):
    @classmethod
    def transform_kline_info(cls, data: Optional[List[List[Any]]]) -> List[Kline]:
        ...


class FeeRateTransformProtocol(Protocol):
    @classmethod
    def transform_fee_rate(cls, data: Optional[Dict]) -> Optional[FeeRate]:
        ...


class FundingRateTransformProtocol(Protocol):
    @classmethod
    def batch_transform_funding_rate(cls, raw_list: list) -> List[FundingRateHistory]:
        ...

    @classmethod
    def transform_funding_rate(cls, data: Optional[Dict]) -> Optional[UniversalFundingRate]:
        ...
