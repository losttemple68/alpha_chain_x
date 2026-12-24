# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field, field_validator
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData, PositionRisk
from alpha_chain_x.models.enums.order_enum import OrderSide, OrderType, OrderStatus
from alpha_chain_x.models.enums.exchange_enum import PositionSide


class BinanceOrderUpdateData(BaseModel):
    """币安合约订单推送原始解析"""
    symbol: str = Field("", alias="s")
    position_side: str = Field("", alias="ps")
    trade_time: int = Field(0, alias="T")
    is_close: bool = Field(False, alias="R")
    order_id: int = Field(0, alias="i")
    client_order_id: str = Field("", alias="c")
    order_price: Decimal = Field(Decimal(0), alias="p")
    avg_fill_price: Decimal = Field(Decimal(0), alias="ap")
    order_qty: Decimal = Field(Decimal(0), alias="q")
    executed_qty: Decimal = Field(Decimal(0), alias="z")
    fill_qty: Decimal = Field(Decimal(0), alias="l")
    trade_fee: Decimal = Field(Decimal(0), alias="n")
    fee_currency: str = Field("", alias="N")
    realized_pnl: Decimal = Field(Decimal(0), alias="rp")
    order_status: str = Field("", alias="X")
    order_type: str = Field("", alias="o")


    class Config:
        populate_by_name = True
        str_to_bool = True


    def to_general(self) -> OrderUpdateData:
        return OrderUpdateData(
            symbol=self.symbol,
            position_side=PositionSide(self.position_side),
            trade_time=self.trade_time,
            is_close=self.is_close,
            order_id=str(self.order_id),
            client_order_id=self.client_order_id,
            order_type=OrderType(self.order_type),
            order_status=OrderStatus(self.order_status),
            order_price=self.order_price,
            avg_fill_price=self.avg_fill_price,
            order_qty=self.order_qty,
            executed_qty=self.executed_qty,
            fill_qty=self.fill_qty,
            trade_fee=self.trade_fee,
            fee_currency=self.fee_currency,
            realized_pnl=self.realized_pnl,
        )


class BinanceSpotExecutionReport(BaseModel):
    symbol: str = Field("", alias="s")
    trade_time: int = Field(0, alias="T")
    order_id: int = Field(0, alias="i")
    client_order_id: str = Field("", alias="c")
    order_price: Decimal = Field(Decimal(0), alias="p")
    order_qty: Decimal = Field(Decimal(0), alias="q")
    executed_qty: Decimal = Field(Decimal(0), alias="z")
    fill_qty: Decimal = Field(Decimal(0), alias="l")
    trade_fee: Decimal = Field(Decimal(0), alias="n")
    fee_currency: Optional[str] = Field("", alias="N")
    order_status: str = Field("", alias="X")
    order_type: str = Field("", alias="o")
    side: str = Field("", alias="S")
    time_in_force: str = Field("", alias="f")
    stop_price: Decimal = Field(Decimal(0), alias="P")
    is_maker: bool = Field(False, alias="m")
    self_trade_prevention: str = Field("", alias="V")

    @field_validator("fee_currency", mode="before")
    def _fee_currency_fallback(cls, v):
        return v or ""

    model_config = {
        "populate_by_name": True,
    }

    def to_general(self) -> OrderUpdateData:
        # 现货无持仓方向、无is_close、无avg_fill_price、无realized_pnl，填空/默认值对齐统一结构体
        is_close = self.side == OrderSide.SELL
        return OrderUpdateData(
            symbol=self.symbol,
            position_side=PositionSide.LONG,
            trade_time=self.trade_time,
            is_close=is_close,
            order_id=str(self.order_id),
            client_order_id=self.client_order_id,
            order_type=OrderType(self.order_type),
            order_status=OrderStatus(self.order_status),
            order_price=self.order_price,
            avg_fill_price=self.order_price,
            order_qty=self.order_qty,
            executed_qty=self.executed_qty,
            fill_qty=self.fill_qty,
            trade_fee=self.trade_fee,
            fee_currency=self.fee_currency,
            realized_pnl=Decimal(0),
        )


class BinancePositionRisk(BaseModel):
    """币安 v2/account.position 原始解析"""
    symbol: str = Field("", alias="symbol")
    position_side: str = Field("", alias="positionSide")
    position_amt: Decimal = Field(Decimal(0), alias="positionAmt")
    entry_price: Decimal = Field(Decimal(0), alias="entryPrice")
    break_even_price: Decimal = Field(Decimal(0), alias="breakEvenPrice")
    mark_price: Decimal = Field(Decimal(0), alias="markPrice")
    unrealized_profit: Decimal = Field(Decimal(0), alias="unRealizedProfit")
    liquidation_price: Decimal = Field(Decimal(0), alias="liquidationPrice")
    isolated_margin: Decimal = Field(Decimal(0), alias="isolatedMargin")
    notional: Decimal = Field(Decimal(0), alias="notional")
    margin_asset: str = Field("", alias="marginAsset")
    isolated_wallet: Decimal = Field(Decimal(0), alias="isolatedWallet")
    initial_margin: Decimal = Field(Decimal(0), alias="initialMargin")
    maint_margin: Decimal = Field(Decimal(0), alias="maintMargin")
    position_initial_margin: Decimal = Field(Decimal(0), alias="positionInitialMargin")
    open_order_initial_margin: Decimal = Field(Decimal(0), alias="openOrderInitialMargin")
    adl: int = Field(0, alias="adl")
    bid_notional: Decimal = Field(Decimal(0), alias="bidNotional")
    ask_notional: Decimal = Field(Decimal(0), alias="askNotional")
    update_time: int = Field(0, alias="updateTime")


    class Config:
        populate_by_name = True


    def to_general(self) -> "PositionRisk":
        """转成通用风控模型（和你 OrderUpdateData 风格一致）"""
        return PositionRisk(
            symbol=self.symbol,
            position_side=PositionSide(self.position_side),
            position_amt=self.position_amt,
            entry_price=self.entry_price,
            mark_price=self.mark_price,
            unrealized_profit=self.unrealized_profit,
            liquidation_price=self.liquidation_price,
            notional=self.notional,
            initial_margin=self.initial_margin,
            maint_margin=self.maint_margin,
            margin_asset=self.margin_asset,
            update_time=self.update_time
        )