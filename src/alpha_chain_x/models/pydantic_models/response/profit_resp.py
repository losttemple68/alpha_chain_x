# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List

from pydantic import Field
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.pydantic_models.base import BaseSchema, ProfitBaseSchema, StrategyProfitBaseSchema


class StrategyProfitSummaryResp(StrategyProfitBaseSchema):
    pass


class StrategyProfitDailySchema(StrategyProfitBaseSchema):
    pass


class StrategyProfitDailyListResp(BaseSchema):
    profit_list: List[StrategyProfitDailySchema] = Field(description="每日利润列表")


class ApiProfitBaseSchema(ProfitBaseSchema):
    api_id: int = Field(description="API实例唯一ID")
    product_type: ProductType = Field(description="产品类型")


class ApiProfitSummaryResp(ApiProfitBaseSchema):
    """汇总利润，无额外字段"""
    pass


class ApiProfitDailyResp(ApiProfitBaseSchema):
    """每日利润，多一个日期"""
    pass