# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class ExchangeOrderHistoryRequest(BaseSchema):
    api_id: int
    symbol: str
    order_id: Optional[str] = None
    start_time: Optional[int] = None
    end_time: Optional[int] = None
    limit: Optional[int] = None
    product_type: Optional[ProductType] = ProductType.USDT_FUTURES