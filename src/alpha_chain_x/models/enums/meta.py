# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from asyncpg.compat import StrEnum
from typing import Optional, List, Dict, Any
from pydantic.dataclasses import dataclass

from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.models.pydantic_models.request.strategy.form_schemas import STRATEGY_FORM_CONFIG
from alpha_chain_x.core.enums import BaseEnum


@dataclass
class StrategyMeta:
    """
    策略元信息
    统一管理：策略标识、展示名称、描述、前端表单配置
    """
    # 策略唯一编码（英文、用于程序判断、存储）
    code: str
    # 前端显示名称（中文）
    label: str
    # 详细描述/备注
    description: str = ""
    # 前端表单渲染配置
    params_schema: Optional[List[Dict[str, Any]]] = None


class StrategyType(BaseEnum):
    """策略类型枚举（全局唯一、用于创建/匹配策略）"""
    GRID = StrategyMeta(
        code="grid",
        label="网格交易策略",
        description="合约区间网格策略（自动低买高卖、震荡行情专用）",
        params_schema=STRATEGY_FORM_CONFIG.get("grid", [])
    )

    @property
    def code(self) -> str:
        return self.value.code

    @property
    def label(self) -> str:
        return self.value.label


class StrategyInstanceStatus(StrEnum):
    """策略实例状态枚举"""
    WAITING = "WAITING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    UNBINDING = "UNBINDING"
    UNBOUND = "UNBOUND"

    @property
    def allowed_from(self) -> list[str]:
        """允许流转到当前状态的来源状态列表"""
        transition_rules: Dict[StrategyInstanceStatus, List[StrategyInstanceStatus]] = {
            self.RUNNING: [self.WAITING, self.PAUSED, self.STOPPED],
            self.PAUSED: [self.RUNNING],
            self.STOPPING: [self.RUNNING, self.PAUSED],
            self.STOPPED: [self.STOPPING],
            self.UNBINDING: [self.WAITING, self.RUNNING, self.PAUSED, self.STOPPING, self.STOPPED],
            self.UNBOUND: [self.UNBINDING],
        }
        sources = transition_rules.get(self, [])
        return [s.value for s in sources]

    @property
    def error_msg(self) -> str:
        """状态不合法转换时提示文案 key"""
        msg_map: Dict[StrategyInstanceStatus, str] = {
            self.RUNNING: MessageKeys.Strategy.STATUS_RUNNING_FORBID_START,
            self.PAUSED: MessageKeys.Strategy.STATUS_PAUSED_FORBID_PAUSE,
            self.STOPPING: MessageKeys.Strategy.STATUS_STOPPING_FORBID_STOP,
            self.STOPPED: MessageKeys.Strategy.STATUS_STOPPED_FORBID_FINISH_STOP,
            self.UNBINDING: MessageKeys.Strategy.STATUS_UNBINDING_FORBID_UNBIND,
            self.UNBOUND: MessageKeys.Strategy.STATUS_UNBOUND_FORBID_FINISH_UNBIND,
        }
        return msg_map.get(self, "状态转换不允许")

    @property
    def callback(self) -> Optional[str]:
        """状态进入后要执行的回调标识"""
        callback_map: Dict[StrategyInstanceStatus, str] = {
            self.STOPPING: "stop",
            self.PAUSED: "pause",
            self.UNBINDING: "unbind",
        }
        return callback_map.get(self)

    @property
    def is_active(self) -> bool:
        """是否正在执行交易（可发单）"""
        return self is self.RUNNING

    @classmethod
    def alive_status_list(cls) -> List[str]:
        """存活状态：未归档、还在策略生命周期内"""
        return [cls.RUNNING.value, cls.PAUSED.value]

    @property
    def is_history(self) -> bool:
        """是否归档历史状态，放到历史列表"""
        return self in (self.STOPPED, self.UNBOUND)

    @classmethod
    def history_status_list(cls) -> List[str]:
        """归档状态值列表，直接给 repo 查询使用"""
        return [cls.STOPPED.value, cls.UNBOUND.value]


class StrategyOperateAction(StrEnum):
    """用户/外部发起的策略操作动作"""
    START = "START"
    PAUSE = "PAUSE"
    STOP = "STOP"
    UNBIND = "UNBIND"


# 操作动作 -> 目标过渡状态映射
ACTION_TARGET_STATUS_MAP: Dict[StrategyOperateAction, StrategyInstanceStatus] = {
    StrategyOperateAction.START: StrategyInstanceStatus.RUNNING,
    StrategyOperateAction.PAUSE: StrategyInstanceStatus.PAUSED,
    StrategyOperateAction.STOP: StrategyInstanceStatus.STOPPING,
    StrategyOperateAction.UNBIND: StrategyInstanceStatus.UNBINDING,
}


class PauseReason(StrEnum):
    """暂停原因枚举"""
    MANUAL = "manual"  # 用户手动暂停，必须手动恢复
    RISK = "risk"      # 风控触发暂停，风控解除可自动恢复
