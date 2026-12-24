# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import Field
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyRunningMetaBase


class StrategyHistoryListResp(BaseSchema):
    total: int = Field(description="列表长度")
    instance_list: list[StrategyRunningMetaBase] = Field(description="策略实例列表")
    page: int = Field(description="当前页码，从1开始")
    page_size: int = Field(description="每页条数")