# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.core.enums import BaseEnum
from enum import IntEnum, StrEnum
from typing import Any, Dict, Optional
from uuid import uuid4
from pydantic import BaseModel, Field
from decimal import Decimal

class StepType(BaseEnum, StrEnum):
    FIXED = "FIXED"              # 固定步长（例如每档价格差10美元）
    PERCENT = "PERCENT"          # 百分比步长（例如每档价格差1%）  
    ATR = "ATR"                  # ATR步长（根据市场波动自动调整）    


class StrategyEvent(StrEnum):
    """策略事件类型"""
    ORDER_FILLED = "order_filled"      # 订单成交


class RiskLevel(IntEnum):
    SAFE      = 0  # 安全
    WARNING   = 1  # 预警（降级）
    DANGER    = 2  # 危险（暂停）


class GlobalMessageType(StrEnum):
    """全局消息类型"""
    STRATEGY_OPERATE = "strategy_operate"           # 策略操作（启动、停止、查询）
    STRATEGY_DETAIL = "strategy_detail"             # 策略运行详情
    STRATEGY_RISK = "strategy_risk"                 # 策略风险
    STRATEGY_POSITION = "strategy_position"         # 策略持仓

    #=============admin================
    STRATEGY_DEBUG_SNAPSHOT = "strategy_debug_snapshot"                     # 策略调试快照
    STRATEGY_SET_DEBUG_PRINT_ENABLED = "strategy_set_debug_print_enabled"   # 设置策略调试打印开关


class ConnectorMessageType(StrEnum):
    """Connector 通道：sub/trade worker 指令、worker上报事件"""
    CREATE_SUBSCRIPTION = "create_subscription"
    CREATE_TRADE = "create_trade"
    ACCOUNT_EVENT = "account_event"
    TRADE_EVENT = "trade_event"
    PLACE_ORDER = "place_order"
    CANCEL_ORDER = "cancel_order"
    GET_POSITION_RISK = "get_position_risk"


# ======================
# 全局通用消息请求体
# ======================
class GlobalMessageRequest(BaseModel):
    """全局通用消息请求（API ↔ Redis Pub/Sub ↔ 服务进程）"""
    target_id: str = Field(..., description="目标ID（通用）")
    type: str = Field(..., description="消息类型字符串，对应 GlobalMessageType / ConnectorMessageType")
    req_id: str = Field(default_factory=lambda: str(uuid4()), description="请求唯一ID")
    data: Optional[Dict[str, Any]] = Field(default=None, description="扩展参数")


# ======================
# 全局通用消息响应体
# ======================
class GlobalMessageReply(BaseModel):
    """全局消息统一回复结构"""
    req_id: str
    target_id: str
    type: str
    success: bool = True
    data: Optional[Any] = None
    error: Optional[str] = None


CONNECTOR_PROXY_TIMEOUT = 3.0
MIN_QTY_EPSILON = Decimal("0.0001")
