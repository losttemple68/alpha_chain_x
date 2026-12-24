# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field
from alpha_chain_x.models.enums.common import LogLevel
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.models.enums.strategy_enums import StrategyLogType


class StrategyLogDTO(BaseModel):
    """策略日志公共字段"""
    user_id: int = Field(..., description="操作用户ID")
    api_id: int = Field(..., description="交易所API账户ID")
    strategy_id: str = Field(..., max_length=64, description="策略运行实例ID")

    log_type: StrategyLogType = Field(..., description="日志分类类型")
    log_level: LogLevel = Field(LogLevel.INFO, description="日志级别")

    symbol: str = Field(..., max_length=32, description="交易对，如BTCUSDT")
    product_type: ProductType = Field(..., max_length=32, description="产品类型：现货/永续/交割")
    instance_status: StrategyInstanceStatus = Field(..., max_length=32, description="记录时策略状态 start/pause/stop")

    title: str = Field(..., max_length=256, description="日志简短标题，前端列表展示")
    message: str = Field(..., description="日志详情文本")
    extra: Optional[dict[str, Any]] = Field(None, description="扩展结构化数据：订单、参数、异常堆栈等")
    created_at: datetime = Field(..., description="创建时间")

    model_config = ConfigDict(from_attributes=True)


class StrategyLogListResp(BaseModel):
    """策略日志分页列表返回"""

    total: int = Field(..., description="总条数")
    items: list[StrategyLogDTO] = Field(default_factory=list, description="日志列表")