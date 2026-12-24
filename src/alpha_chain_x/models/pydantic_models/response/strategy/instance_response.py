# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

# 策略实例返回
from datetime import datetime
from decimal import Decimal
from typing import Optional
from pydantic import Field
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.internal.strategy.stats import PositionStats


class StrategyRunningMetaBase(BaseSchema):
    """基础元信息，列表专用"""
    strategy_id: str = Field(description="策略实例唯一ID")
    symbol: str = Field(description="交易对")
    product_type: ProductType = Field(description="产品类型")
    position_side: PositionSide = Field(description="持仓方向")
    leverage: int = Field(description="杠杆倍数")
    initial_capital: Decimal = Field(description="初始资金/最大投入金额")
    max_hold_orders: int = Field(description="最大持仓单数上限")
    code: str = Field(description="策略编码")
    config_id: str = Field(description="策略配置ID")
    instance_name: str = Field(description="策略实例名称")
    status: str = Field(description="策略运行状态")
    start_time: datetime = Field(description="启动时间戳(ms)")


class StrategyInstanceListResp(BaseSchema):
    total: int = Field(description="列表长度")
    instance_list: list[StrategyRunningMetaBase] = Field(description="策略实例列表")


#------------------------------持仓列表-----------------------------------
class StrategyPositionGroupBase(BaseSchema):
    """基类：所有分组ID、统计信息，不含 position_list"""
    total_count: int = Field(description="当前持仓明细总条数")
    strategy_id: str = Field(description="策略实例唯一ID")

    long_active_order_ids: list[str] = Field(description="多头持仓成交单ID集合")
    short_active_order_ids: list[str] = Field(description="空头持仓成交单ID集合")

    pending_long_open_order_ids: list[str] = Field(description="多头未成交挂单ID集合")
    pending_short_open_order_ids: list[str] = Field(description="空头未成交挂单ID集合")

    pending_long_close_order_ids: list[str] = Field(description="多头平仓挂单ID集合")
    pending_short_close_order_ids: list[str] = Field(description="空头平仓挂单ID集合")

    long_close_open_order_ids: list[str] = Field(description="多头：已被平仓的开仓订单ID集合")
    long_close_close_order_ids: list[str] = Field(description="多头：平仓成交订单ID集合")
    short_close_open_order_ids: list[str] = Field(description="空头：已被平仓的开仓订单ID集合")
    short_close_close_order_ids: list[str] = Field(description="空头：平仓成交订单ID集合")

    canceled_long_open_order_ids: list[str] = Field(description="多头开仓撤单ID集合")
    canceled_short_open_order_ids: list[str] = Field(description="空头开仓撤单ID集合")
    canceled_long_close_order_ids: list[str] = Field(description="多头平仓撤单ID集合")
    canceled_short_close_order_ids: list[str] = Field(description="空头平仓撤单ID集合")


class StrategyPositionListResp(StrategyPositionGroupBase):
    """子类：继承分组基类，额外带上订单映射字典"""
    position_list: dict[str, Optional[OrderUpdateData]] = Field(description="订单ID -> 订单明细映射字典")


#------------------------------持仓风险-----------------------------------
class StrategyRiskResp(PositionStats):
    """单个策略整体风险（单策略仅1个交易对，继承单仓风险，补充策略维度字段）"""
    strategy_id: str = Field(description="策略实例ID")