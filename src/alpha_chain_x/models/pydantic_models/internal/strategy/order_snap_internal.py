# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from pydantic import Field
from alpha_chain_x.models.enums.exchange_enum import Exchange, PositionSide, ProductType
from alpha_chain_x.models.enums.grid_enums import OrderSnapRemark
from alpha_chain_x.models.enums.order_enum import OrderOperateType
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.internal.strategy.snap_meta import AnyOrderSnapContent
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyPositionGroupBase


class _OrderSnapBase(BaseSchema):
    """公共基础字段：创建入参、返回DTO共用，本文件内继承使用"""
    user_id: int = Field(description="所属用户ID")
    strategy_id: str = Field(description="策略实例唯一ID")
    client_order_id: str = Field(description="本地客户端订单ID")
    operate_type: OrderOperateType = Field(description="下单动作类型")
    exchange: Exchange = Field(description="交易所标识")
    current_price : Decimal = Field(description="当前价格")
    current_indicators: SymbolIndicators = Field(description="当前K线指标")
    symbol: str = Field(description="交易对")
    product_type: ProductType = Field(description="产品类型")
    position_side: PositionSide = Field(description="持仓方向")
    position_list: StrategyPositionGroupBase = Field(description="当前持仓列表")
    snap_remark: OrderSnapRemark = Field(description="策略动作标记枚举码")
    remark: str = Field(description="备注，可存放下单失败原因")
    snap_content: AnyOrderSnapContent = Field(description="策略决策上下文，不同策略结构不同")


class CreateOrderSnapReq(_OrderSnapBase):
    """Repository 创建快照入参结构体，service -> repo 内部流转"""
    pass