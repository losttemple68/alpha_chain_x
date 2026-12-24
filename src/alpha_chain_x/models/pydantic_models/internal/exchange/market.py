# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import BaseModel, Field
from decimal import Decimal
from typing import List, Optional
from alpha_chain_x.models.enums.exchange_enum import Exchange, Symbol


class ExchangeAccountConfig(BaseModel):
    """交易所账户配置"""
    exchange: Exchange = Field(..., description="交易所名称")
    api_key: str
    api_secret_encrypted: str
    passphrase_encrypted: Optional[str] = None


class AssetBalanceDTO(BaseModel):
    """统一资产条目，现货、合约共用"""
    symbol: str
    available: Decimal


class AccountBalanceDTO(BaseModel):
    """统一账户余额DTO，现货、合约共用"""
    available: Decimal
    assets: List[AssetBalanceDTO]


class Kline(BaseModel):
    open_time: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    close_time: Optional[int] = None


# 2. K线列表（返回给回测 / 前端使用）
class KlineData(BaseModel):
    symbol: Symbol              # 交易对
    interval: str               # 周期 1m 5m 1h
    data: List[Kline]
    start_ts: int
    end_ts: int


class MarketTicker(BaseModel):
    """行情Ticker结构化模型"""
    symbol: str = Field(..., description="交易对")
    last_price: Decimal = Field(Decimal(0), description="最新成交价")
    base_coin: Optional[str] = Field(None, description="基础币种")
    timestamp: int = Field(0, description="时间戳")

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {Decimal: str}


class FeeRate(BaseModel):
    """手续费率"""
    maker: Decimal = Field(..., description="挂单手续费率 eg: 0.0002 = 0.02%")
    taker: Decimal = Field(..., description="吃单手续费率 eg: 0.0004 = 0.04%")

    class Config:
        from_attributes = True


class FundingRateItem(BaseModel):
    """资金费率单条数据（用于列表、缓存）"""
    symbol: str
    funding_rate: str
    funding_time: int

    class Config:
        from_attributes = True


class FundingRateHistory(BaseModel):
    """历史资金费率"""
    records: List[FundingRateItem] = []


class UniversalFundingRate(BaseModel):
    """
    跨交易所通用资金费率模型
    """
    # 交易对（统一格式：BTCUSDT）
    symbol: str
    # 标记价格（合约强平、盈亏核心价格）
    mark_price: Optional[float] = None
    # 当期资金费率（唯一用来算钱的字段）
    funding_rate: Optional[float] = None
    # 下次结算时间（毫秒时间戳）
    next_funding_time: Optional[int] = None
    # 数据更新时间
    update_time: Optional[int] = None


class ExchangeSymbolInfo(BaseModel):
    """交易所交易对元数据）"""
    symbol: str = Field(..., description="交易对 BTCUSDT")
    price_precision: int
    quantity_precision: int

    tick_size: Decimal = Field(..., description="价格最小步进")
    min_price: Decimal = Field(..., description="最小挂单价格")
    max_price: Decimal = Field(..., description="最大挂单价格")

    step_size: Decimal = Field(..., description="数量最小步进")
    min_qty: Decimal = Field(..., description="最小下单数量")
    max_qty: Decimal = Field(..., description="最大下单数量")
    min_notional: Decimal = Field(..., description="最小名义价值(USDT)")

