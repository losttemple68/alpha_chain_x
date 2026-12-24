# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

# 策略参数配置
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field, field_validator
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.request.strategy.strategy_request import StrategyCommonParams
from alpha_chain_x.utils.serializers import parse_and_clean_params


class CreateStrategyConfigRequest(StrategyCommonParams):
    config_name: str = Field(..., description="策略名称")


class CreateStrategyInstanceByConfigRequest(BaseModel):
    config_id: str = Field(..., description="策略配置ID")
    instance_name: str = Field(..., description="策略实例名称")


class UpdateStrategyConfigRequest(BaseSchema):
    config_id: str = Field(..., description="策略配置ID")
    config_name: Optional[str] = Field(None, description="策略名称")
    api_id: Optional[int] = Field(None, description="API ID")
    symbol: Optional[str] = Field(None, description="交易对")
    position_side: Optional[PositionSide] = Field(None, description="持仓方向")
    product_type: Optional[ProductType] = Field(None, description="产品类型")
    leverage: Optional[int] = Field(None, description="杠杆倍数")
    initial_capital: Optional[Decimal] = Field(None, description="初始资金")
    max_hold_orders: Optional[int] = Field(None, description="最大持仓订单数")
    code: Optional[str] = Field(None, description="策略模板ID")
    params: Optional[dict] = Field(None, description="策略参数")

    @field_validator("params", mode="before")
    @classmethod
    def parse_params(cls, v):
        return parse_and_clean_params(v)
    

