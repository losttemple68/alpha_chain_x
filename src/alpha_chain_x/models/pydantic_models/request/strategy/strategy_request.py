# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from decimal import Decimal
from pydantic import Field, field_validator
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.models.enums.meta import StrategyType
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.request.strategy.params_request import GridParams
from alpha_chain_x.utils.serializers import parse_and_clean_params


class StrategyCommonParams(BaseSchema):
    # 策略公共参数，创建策略，执行策略都需要
    api_id: int = Field(..., description="API ID")
    symbol: str = Field(..., description="交易对")
    position_side: PositionSide = Field(..., description="持仓方向")
    product_type: ProductType = Field(..., description="产品类型")
    leverage: int = Field(..., description="杠杆倍数")
    initial_capital: Decimal = Field(..., description="初始资金")
    max_hold_orders: int = Field(..., description="最大持仓订单数")
    code: str = Field(..., description="策略模板ID")
    params: Optional[dict] = Field(None, description="策略参数")

    @field_validator("params", mode="before")
    @classmethod
    def parse_params(cls, v):
        return parse_and_clean_params(v)

    def validate_params(self):
        if not self.params:
            return None

        if self.code == StrategyType.GRID.value.code:
            return GridParams(**self.params)

        raise ValueError(MessageKeys.Strategy.UNSUPPORTED_STRATEGY_TYPE)


class StrategyRunningBaseParmas(StrategyCommonParams):
    # 策略运行时公共参数(创建策略参数，策略实例，回测)
    user_id: int = Field(..., description="用户ID")
    exchange: str = Field(..., description="交易所名称")