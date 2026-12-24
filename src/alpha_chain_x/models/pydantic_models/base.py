# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from decimal import Decimal
from typing import Any
from pydantic import BaseModel, Field, field_serializer, model_validator
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.utils.number_utils import decimal_to_str


class BaseSchema(BaseModel):
    """请求基类（支持驼峰命名）"""
    class Config:
        from_attributes = True  # 直接ORM对象转Schema

    @model_validator(mode="before")
    @classmethod
    def _fill_none_decimal_fields(cls, data: Any) -> Any:
        decimal_fields = {
            name
            for name, field in cls.model_fields.items()
            if field.annotation is Decimal
        }
        if not decimal_fields:
            return data

        if isinstance(data, dict):
            # 不原地改，避免污染调用方复用的 dict
            data = dict(data)
            for name in decimal_fields:
                if data.get(name) is None:
                    data[name] = Decimal("0")
            return data

        values = {
            name: getattr(data, name, None) for name in cls.model_fields
        }
        for name in decimal_fields:
            if values.get(name) is None:
                values[name] = Decimal("0")
        return values

    @field_serializer('*')
    def serialize_all_decimal(self, v):
        if isinstance(v, Decimal):
            return decimal_to_str(v)
        return v


class ProfitBaseSchema(BaseSchema):
    profit_loss: Decimal = Field(DECIMAL_ZERO, description="当日净盈亏")
    calc_profit_loss: Decimal = Field(DECIMAL_ZERO, description="当日内部核算真实盈亏")
    trading_fee: Decimal = Field(DECIMAL_ZERO, description="当日手续费")
    funding_fee: Decimal = Field(DECIMAL_ZERO, description="当日资金费")
    daily_turnover: Decimal = Field(DECIMAL_ZERO, description="当日成交额")

    total_profit_loss: Decimal = Field(DECIMAL_ZERO, description="累计总盈亏")
    total_calc_profit_loss: Decimal = Field(DECIMAL_ZERO, description="累计内部核算真实盈亏")
    total_trading_fee: Decimal = Field(DECIMAL_ZERO, description="累计总手续费")
    total_funding_fee: Decimal = Field(DECIMAL_ZERO, description="累计总资金费")
    cumulative_turnover: Decimal = Field(DECIMAL_ZERO, description="累计总成交额")

    current_asset: Decimal = Field(DECIMAL_ZERO, description="当前总资产")
    date: datetime = Field(description="统计日期")


class StrategyProfitBaseSchema(ProfitBaseSchema):
    strategy_id: str = Field(description="策略实例唯一ID")
    initial_capital: Decimal = Field(description="策略初始资金")
    peak_asset: Decimal = Field(DECIMAL_ZERO, description="历史资产峰值")
    drawdown_rate: Decimal = Field(DECIMAL_ZERO, description="当前回撤率，小数")
    max_drawdown_rate: Decimal = Field(DECIMAL_ZERO, description="历史最大回撤率")


