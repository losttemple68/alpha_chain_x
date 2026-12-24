# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import Field
from alpha_chain_x.models.enums.order_enum import OrderOperateType
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class OrderSnap(BaseSchema):
    client_order_id: str = Field(..., description="客户端订单ID")
    operate_type: OrderOperateType = Field(..., description="订单操作类型")