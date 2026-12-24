# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from alpha_chain_x.models.enums.exchange_enum import Exchange, PositionSide, ProductType, Symbol
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class StrategyModelResponse(BaseModel):
    code: str
    label: str
    description: str
    params_schema: Optional[List[Dict[str, Any]]] = None

    class Config:
        from_attributes = True


class StrategyModelListResponse(BaseModel):
    # 可以扩展：total, page, size 等
    items: List[StrategyModelResponse]


class CreateStrategyConfigResponse(BaseModel):
    config_id: str


#===================================================================================#
class StrategyConfigBase(BaseModel):
    config_id: str
    code: str
    config_name: str

    class Config:
        from_attributes = True


class StrategyConfigResponse(StrategyConfigBase):
    params: Optional[Dict[str, Any]] = None
    exchange: Exchange
    symbol: Symbol
    product_type: ProductType
    position_side: PositionSide
    leverage: int
    initial_capital: float
    max_hold_orders: int


class StrategyConfigListResponse(StrategyConfigBase):
    pass


class StrategyConfigListPageResponse(BaseModel):
    items: List[StrategyConfigListResponse]


class CreateStrategyInstanceByConfigResponse(BaseModel):
    strategy_id: str


class UpdateStrategyConfigResponse(BaseSchema):
    config_id: str = Field(..., description="策略配置ID")