# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

# 策略实例
from datetime import datetime
from decimal import Decimal
from pydantic import Field
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus, StrategyOperateAction
from alpha_chain_x.models.pydantic_models.base import BaseSchema
from alpha_chain_x.models.pydantic_models.request.strategy.strategy_request import StrategyRunningBaseParmas


class StrategyOperateRequest(BaseSchema):
    strategy_id: str = Field(..., description="策略ID")
    operate: StrategyOperateAction  = Field(..., description="操作类型")


class StrategyRunningParams(StrategyRunningBaseParmas):
    """
    策略运行时 - 参数模型
    对应StrategyRunning表
    """
    # 策略运行时
    strategy_id: str = Field(..., description="策略实例唯一ID")
    config_id: str = Field(..., description="策略配置ID")
    instance_name: str = Field(..., description="策略实例名称")
    status: StrategyInstanceStatus = Field(..., description="策略运行状态")
    available_balance: Decimal = Field(..., description="可用余额")
    profit: Decimal = Field(..., description="已实现利润")
    start_time: datetime = Field(..., description="启动时间戳(ms)")


class StrategyInstanceParams(StrategyRunningBaseParmas):
    config_id: str = Field(..., description="策略配置ID")
    config_name: str = Field(..., description="策略名称")