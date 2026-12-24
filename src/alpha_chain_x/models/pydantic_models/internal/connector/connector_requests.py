# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Any, Optional, Self
from pydantic import Field

from alpha_chain_x.models.enums.exchange_enum import Exchange, PositionSide, ProductType
from alpha_chain_x.models.enums.order_enum import OrderSide, OrderType
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class PlaceOrderRequest(BaseSchema):
    """报单请求结构体，强类型，替代裸 dict"""

    api_key: str = Field(description="API Key")
    symbol: str = Field(description="交易对/合约符号")
    side: OrderSide = Field(description="买卖方向")
    position_side: PositionSide = Field(description="持仓方向")
    quantity: Decimal = Field(description="下单数量")
    strategy_id: str = Field(description="策略 ID")
    order_type: OrderType = Field(description="订单类型")
    product_type: ProductType = Field(description="产品类型")
    price: Optional[Decimal] = Field(default=None, description="限价单价格，市价单为 None")
    client_order_id: Optional[str] = Field(default=None, description="客户端订单 ID")

    def to_dict(self) -> dict[str, Any]:
        return {
            "api_key": self.api_key,
            "symbol": self.symbol,
            "side": self.side.value,
            "position_side": self.position_side.value,
            "quantity": str(self.quantity),
            "strategy_id": self.strategy_id,
            "order_type": self.order_type.value,
            "product_type": self.product_type.value,
            "price": str(self.price) if self.price is not None else None,
            "client_order_id": self.client_order_id,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> Self:
        if not d:
            raise ValueError("PlaceOrderRequest.from_dict: empty payload")
        return cls.model_validate(d)


class CancelOrderRequest(BaseSchema):
    """撤单请求结构体"""
    api_key: str = Field(description="API Key")
    symbol: str = Field(description="交易对/合约符号")
    order_id: str = Field(description="订单 ID")
    strategy_id: str = Field(description="策略 ID")
    product_type: ProductType = Field(
        default=ProductType.USDT_FUTURES,
        description="产品类型"
    )
    new_client_order_id: Optional[str] = Field(default=None, description="SPOT需要")

    def to_dict(self) -> dict[str, Any]:
        return {
            "api_key": self.api_key,
            "symbol": self.symbol,
            "order_id": self.order_id,
            "strategy_id": self.strategy_id,
            "product_type": self.product_type.value,
            "new_client_order_id": self.new_client_order_id,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> Self:
        if not d:
            raise ValueError("CancelOrderRequest.from_dict: empty payload")
        return cls.model_validate(d)


class TradeClientConfig(BaseSchema):
    """交易连接创建配置，传给 connector 建立交易所 WS/REST 会话"""
    exchange: Exchange = Field(description="交易所类型")
    product_type: ProductType = Field(description="产品类型")
    api_key: str = Field(description="API Key")
    api_secret_encrypted: str = Field(description="API Secret（加密后）")
    strategy_id: str = Field(description="策略 ID")
    extra: Optional[dict] = Field(default=None, description="扩展参数")

    def to_dict(self) -> dict[str, Any]:
        return {
            "exchange": self.exchange.value,
            "product_type": self.product_type.value,
            "api_key": self.api_key,
            "api_secret_encrypted": self.api_secret_encrypted,
            "strategy_id": self.strategy_id,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> Self:
        if not d:
            raise ValueError("TradeClientConfig.from_dict: empty payload")
        return cls.model_validate(d)


class CreateSubscriptionConfig(BaseSchema):
    """订阅通道创建配置，传给 connector 创建行情/订单订阅"""

    exchange: str = Field(description="交易所标识")
    api_key: str = Field(description="API Key")
    api_secret_encrypted: Optional[str] = Field(description="API Secret（加密后）, 现货才需要")
    product_type: ProductType = Field(description="产品类型")
    strategy_id: str = Field(description="策略 ID")

    def to_dict(self) -> dict[str, Any]:
        return {
            "exchange": self.exchange,
            "api_key": self.api_key,
            "api_secret_encrypted": self.api_secret_encrypted,
            "product_type": self.product_type.value,
            "strategy_id": self.strategy_id,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> Self:
        if not d:
            raise ValueError("CreateSubscriptionConfig.from_dict: empty payload")
        return cls.model_validate(d)


class PositionRiskQuery(BaseSchema):
    """仓位风险查询配置，传给交易服务查询指定策略/交易对的仓位"""

    api_key: str = Field(description="API Key")
    symbol: str = Field(description="交易对/合约符号")
    strategy_id: str = Field(description="策略 ID")
    product_type: ProductType = Field(
        default=ProductType.USDT_FUTURES,
        description="产品类型"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "api_key": self.api_key,
            "symbol": self.symbol,
            "strategy_id": self.strategy_id,
            "product_type": self.product_type.value,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> Self:
        if not d:
            raise ValueError("PositionRiskQuery.from_dict: empty payload")
        return cls.model_validate(d)
