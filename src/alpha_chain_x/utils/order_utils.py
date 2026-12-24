# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
import uuid
from typing import Optional
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.exchange_enum import Exchange, PositionSide, QuoteCoin, Symbol
from alpha_chain_x.models.enums.order_enum import OrderSide, OrderStatus
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData


def generate_client_order_id(
    open_client_order_id: Optional[str] = None,
    exchange: Optional[Exchange] = None,
    symbol: Optional[Symbol] = None,
) -> str:
    if open_client_order_id is not None:
        raw_open_suffix = open_client_order_id.removeprefix("s_open_")
        new_rand = uuid.uuid4().hex[:8]
        return f"s_close_{raw_open_suffix}_{new_rand}"

    PREFIX = "s"
    tag = "open"

    ex_part = str(exchange).lower()[:3] if exchange else "ex"

    sym_part = "sym"
    if symbol is not None:
        sym_str = symbol.value
        sym_part = sym_str.replace("/", "").replace("-", "")[:6].upper()

    rand_part = uuid.uuid4().hex[:8]
    return f"{PREFIX}_{tag}_{ex_part}_{sym_part}_{rand_part}"


def refresh_close_client_order_id(close_client_id: str) -> str:
    prefix = "s_close_"
    if not close_client_id.startswith(prefix):
        raise ValueError(f"传入ID不是合法平仓订单ID，输入：{close_client_id}")

    suffix_part = close_client_id.removeprefix(prefix)
    parts = suffix_part.rsplit("_", 1)
    if len(parts) != 2:
        raise ValueError(f"平仓ID格式非法，正确格式：s_close_xxx_8位随机，输入：{close_client_id}")

    raw_open_suffix, _old_rand = parts
    new_rand = uuid.uuid4().hex[:8]
    return f"{prefix}{raw_open_suffix}_{new_rand}"


def is_strategy_internal_order(client_order_id: Optional[str]) -> bool:
    if not client_order_id:
        return False
    return client_order_id.startswith("s_")


def get_open_client_id_from_close(close_client_id: Optional[str]) -> Optional[str]:
    if not close_client_id:
        return None

    if not close_client_id.startswith("s_close_"):
        return None
    body = close_client_id.removeprefix("s_close_")
    open_raw_part = "_".join(body.split("_")[:-1])
    return f"s_open_{open_raw_part}"


def is_close_order_by_client_id(client_order_id: Optional[str]) -> bool:
    if not client_order_id:
        return False

    return client_order_id.startswith("s_close_")


def generate_unique_id(prefix: str = "backtest") -> str:
    unique_str = uuid.uuid4().hex[:8]
    return f"{prefix}_{unique_str}"


def is_new_order(status: OrderStatus) -> bool:
    return status == OrderStatus.NEW


def is_filled_order(status: OrderStatus) -> bool:
    return status == OrderStatus.FILLED


def is_canceled_order(status: OrderStatus) -> bool:
    return status == OrderStatus.CANCELED


def is_expired_order(status: OrderStatus) -> bool:
    return status == OrderStatus.EXPIRED or status == OrderStatus.EXPIRED_IN_MATCH


def get_order_side(position_side: PositionSide, is_close: bool) -> OrderSide:
    if position_side == PositionSide.LONG:
        return OrderSide.SELL if is_close else OrderSide.BUY

    return OrderSide.BUY if is_close else OrderSide.SELL


def calc_fee_in_usdt(order: OrderUpdateData, price: Optional[Decimal] = None) -> Decimal:
    fee = order.trade_fee
    fee_coin = order.fee_currency

    if not fee_coin or fee <= DECIMAL_ZERO:
        return Decimal("0")

    price = price if price is not None else order.avg_fill_price

    if fee_coin == QuoteCoin.USDT:
        return fee

    if fee_coin == order.symbol.replace(QuoteCoin.USDT, ""):
        return fee * price

    logger.error(f'订单手续费币种转换错误，请检查！')
    return DECIMAL_ZERO


def is_close_position(position_side: PositionSide, side: OrderSide) -> bool:
    if position_side == PositionSide.LONG:
        return side == OrderSide.SELL
    elif position_side == PositionSide.SHORT:
        return side == OrderSide.BUY
    return False