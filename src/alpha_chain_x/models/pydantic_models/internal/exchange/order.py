# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Generic, NamedTuple, Optional, Any, Dict, TypeVar, List
from pydantic import BaseModel, Field, field_validator
from decimal import Decimal
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.order_enum import OrderType, OrderStatus
from alpha_chain_x.models.enums.exchange_enum import PositionSide, UserEventType, WsMethodCommon
from alpha_chain_x.models.pydantic_models.base import BaseSchema

T = TypeVar("T")


class OrderResult(BaseModel):
    """订单回调结果标准化结构"""
    status: Optional[str]
    timestamp: float
    error_code: Optional[int]
    error_msg: Optional[str]
    raw_data: Dict[str, Any]


# 公共基础父类：对外展示通用字段
class BaseOrderData(BaseSchema):
    symbol: str = Field(description="交易对")
    position_side: PositionSide = Field(description="持仓方向 LONG/SHORT")
    trade_time: int = Field(default=0, description="成交毫秒时间戳")
    is_close: bool = Field(default=False, description="是否平仓单")
    order_id: str = Field(default="", description="交易所订单ID")
    client_order_id: str | None = Field(default=None, description="客户端订单ID")
    order_price: Decimal = Field(default=DECIMAL_ZERO, description="委托价格")
    avg_fill_price: Decimal = Field(default=DECIMAL_ZERO, description="平均成交价")
    executed_qty: Decimal = Field(default=DECIMAL_ZERO, description="成交数量")
    trade_fee: Decimal = Field(default=DECIMAL_ZERO, description="手续费")
    fee_currency: str | None = Field(default=None, description="手续费币种")
    realized_pnl: Decimal = Field(default=DECIMAL_ZERO, description="该笔成交已实现盈亏")


class OrderUpdateData(BaseOrderData):
    """内部：全交易所统一WS推送原始订单数据"""
    order_type: OrderType = Field(default=OrderType.MARKET, description="订单类型")
    order_status: OrderStatus = Field(default=OrderStatus.NEW, description="订单状态")
    order_qty: Decimal = Field(default=DECIMAL_ZERO, description="委托数量")
    fill_qty: Decimal = Field(default=DECIMAL_ZERO, description="本次成交数量")

    def __repr__(self):
        return (
            f"Order[{self.order_id}]({self.symbol} {self.position_side} "
            f"{self.order_status} exec={self.executed_qty})"
        )


class DbOrderUpdateData(OrderUpdateData):
    id: int = Field(default=0, description="数据库自增主键，用于稳定排序")


class FundingFee(BaseSchema):
    """资金费业务实体（来自 income 接口，完整扣费记录）"""
    symbol: str = Field(description="交易对，如 BTCUSDT")
    first_income: Decimal = Field(description="第一条资金费；负数=扣费，正数=收款")
    second_income: Decimal = Field(description="第二条资金费；负数=扣费，正数=收款")
    funding_timestamp: int = Field(description="资金费结算时间戳，毫秒")


class UserEvent(BaseModel, Generic[T]):
    event: UserEventType
    symbol: Optional[str] = Field(None, description="事件所属交易对，无则None")
    data: Optional[T]


class PositionRisk(BaseSchema):
    """持仓风险模型"""
    symbol: str                          # 交易对符号
    position_side: PositionSide          # 持仓方向：LONG(多) / SHORT(空) / BOTH(单向模式)
    position_amt: Decimal                # 持仓数量（正数多仓，负数空仓）
    entry_price: Decimal                 # 开仓均价（成本价）
    mark_price: Decimal                  # 标记价格（交易所计算盈亏/爆仓的依据）
    unrealized_profit: Decimal           # 未实现盈亏（浮盈/浮亏，风控核心字段）
    liquidation_price: Decimal           # 爆仓价格（为0表示无爆仓风险）
    notional: Decimal                    # 仓位名义价值（仓位面值）
    initial_margin: Decimal              # 初始保证金（开仓所占用的保证金）
    maint_margin: Decimal                # 维持保证金（维持仓位不爆仓的最低保证金）
    margin_asset: str                    # 保证金资产，一般为 USDT
    update_time: int                     # 数据更新时间戳（毫秒）

    def __repr__(self):
        # 只影响打印，保留4位小数
        return (
            f"PositionRisk({self.symbol} {self.position_side} "
            f"amt={self.position_amt.quantize(Decimal('0.0001'))} "
            f"entry={self.entry_price.quantize(Decimal('0.0001'))} "
            f"mark={self.mark_price.quantize(Decimal('0.0001'))} "
            f"pnl={self.unrealized_profit.quantize(Decimal('0.0001'))})"
        )

    class Config:
        arbitrary_types_allowed = True   # 允许接收非 pydantic 类型（如 Decimal 等）
        populate_by_name = True          # 允许通过字段名赋值，而不仅限于 alias

    @field_validator("position_side", mode="before")
    @classmethod
    def parse_position_side(cls, v):
        if isinstance(v, str):
            return PositionSide(v.upper())
        return v


class WsMessageResponse(BaseModel):
    method: WsMethodCommon
    strategy_id: str
    data: Optional[List[PositionRisk]] = None
    error: Optional[Dict[str, Any]] = None


class OrderGroupKey(NamedTuple):
    side: PositionSide
    is_close: bool
