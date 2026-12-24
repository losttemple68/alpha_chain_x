# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import re
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.common import LogLevel


H4_TREND_CHECK_INTERVAL = 3600    # 1小时检查一次H4趋势，避免频繁触发

class IndicatorConst:
    """技术指标默认周期"""
    ATR_DEFAULT = 14
    ADX_DEFAULT = 14
    RSI_DEFAULT = 24

    _IND_PERIOD_REG = re.compile(r"^([A-Z]+)_(\d+)$")

    @classmethod
    def get_period(cls, field_name: str) -> int:
        # 优先解析后缀数字
        m = cls._IND_PERIOD_REG.match(field_name)
        if m:
            return int(m.group(2))
        # 无后缀，匹配默认值
        if field_name == "RSI":
            return cls.RSI_DEFAULT
        elif field_name == "ATR":
            return cls.ATR_DEFAULT
        elif field_name == "ADX":
            return cls.ADX_DEFAULT

        raise ValueError(f"未知指标字段 {field_name}")


class AtrAvgPeriod(Enum):
    """ATR二次平滑ATR_AVG专用周期枚举（1min/1h/4h）"""
    M1 = 10
    H1 = 20
    H4 = 20


class IndicatorType(StrEnum):
    """指标类型枚举"""
    RSI_24 = "RSI_24"
    ADX = "ADX"
    ATR = "ATR"
    ATR_AVG = "ATR_AVG"
    PRICE_CHANGE = "PRICE_CHANGE"


class RsiThreshold(Enum):
    """RSI 风控阈值"""
    OVERSOLD = Decimal("30")   # 超卖线
    OVERBOUGHT = Decimal("70") # 超买线


class AdxTrendStrength(IntEnum):
    NO_TREND = 25                   # ADX <25 震荡
    WEAK_TREND = 40                 # 25 ≤ ADX <40 弱趋势
    STRONG_TREND = 60               # 40 ≤ ADX <60 强趋势
    VERY_STRONG_TREND = 70          # 60 ≤ ADX <70 极强趋势
    MAX_ADX_VALUE = 100             # ADX ≥70 极端趋势


class TrendState(StrEnum):
    NO_TREND = "no_trend"
    WEAK_TREND = "weak_trend"
    STRONG_TREND = "strong_trend"
    VERY_STRONG_TREND = "very_strong_trend"
    EXTREME_TREND = "extreme_trend"


class ShiftSignal(Enum):
    """趋势切换信号（行情驱动）"""
    NO_SHIFT = "NO_SHIFT"  # 维持原有趋势，不切换
    SHIFT = "SHIFT"        # 趋势满足条件，执行切换


# --------------------------
# 价格偏离中枢风险区间
# --------------------------
class MidShiftConfig(Enum):
    BREAK_MULTI_4H = Decimal("1.5")
    RESET_MULTI_4H = Decimal("3.0")    # 超大偏移阈值：≥3倍4H ATR 视为中线严重滞后，豁免1H波动确认
    # 1H短期波动率放大过滤系数（不再和价格差值对比，用于确认动能）
    VOL_MULTI_1H = Decimal("1.15")


# --------------------------
# 中级行情触发与网格扩倍
# --------------------------
class MediumTrendCoeff(Enum):
    TREND_TRIGGER = Decimal("1.2")    # 中级行情启动系数
    GRID_EXPAND = Decimal("1.1")      # 中级行情网格扩大系数


# --------------------------
# 交易成本补偿
# --------------------------
class TradeCost(Enum):
    COMPENSATE = Decimal("1.05")  # 手续费+滑点补偿系数


class PositionDeviationLimit(Enum):
    NO_ACTION_MAX = Decimal("1.5")    # 0 ~ 1.5倍：不做任何止盈调整
    LIGHT_START = Decimal("1.5")      # 轻度收敛起始
    MEDIUM_START = Decimal("3.0")     # 中度收敛起始，同步监控中枢移位条件
    DEEP_START = Decimal("6.0")       # 重度收敛起始


class TpConvergeRatio(Enum):
    NO_ADJUST = DECIMAL_ZERO         # 不移动止盈
    LIGHT = Decimal("0.5")           # 轻度收敛 0.5 * 1H ATR
    MEDIUM = Decimal("1.0")          # 中度收敛 1.0 * 1H ATR
    DEEP = Decimal("1.5")            # 重度收敛 1.5 * 1H ATR
    EXTREME = Decimal("2.0")         # 极端深套兜底 2.0 * 1H ATR


class StrategyLogType(StrEnum):
    # 生命周期
    START = "start"
    PAUSE = "pause"
    RESUME = "resume"
    STOP = "stop"
    INIT = "init"
    UNBIND = "unbind"

    # 网格构建
    GRID_INIT = "grid_init"
    GRID_REBUILD = "grid_rebuild"
    GRID_REBUILD_FAILED = "grid_rebuild_failed"

    # 订单
    ORDER_OPEN_FILLED = "order_open_filled"
    ORDER_CLOSE_FILLED = "order_close_filled"
    ORDER_CANCELED = "order_canceled"
    ORDER_REFILL = "order_refill"

    # 止盈 / 劣仓
    TP_ADJUST = "tp_adjust"
    BAD_POS_SCAN = "bad_pos_scan"

    # 风控 / 趋势
    RISK_TRIGGER = "risk_trigger"
    H4_TREND = "h4_trend"
    STOP_LOSS = "stop_loss"

    # 异常
    EXCEPTION = "exception"
    @property
    def title(self) -> str:
        """获取该日志类型的默认标题"""
        return _STRATEGY_LOG_TEMPLATES[self][0]

    @property
    def default_level(self) -> LogLevel:
        """获取该日志类型的默认级别"""
        return _STRATEGY_LOG_TEMPLATES[self][1]


_STRATEGY_LOG_TEMPLATES: dict[StrategyLogType, tuple[str, LogLevel]] = {
    # 生命周期
    StrategyLogType.INIT: ("策略初始化完成", LogLevel.INFO),
    StrategyLogType.START: ("网格策略启动", LogLevel.INFO),
    StrategyLogType.PAUSE: ("网格策略暂停", LogLevel.INFO),
    StrategyLogType.RESUME: ("网格策略恢复", LogLevel.INFO),
    StrategyLogType.STOP: ("网格策略停止", LogLevel.WARNING),
    StrategyLogType.UNBIND: ("策略已解绑仓位", LogLevel.WARNING),

    # 网格构建
    StrategyLogType.GRID_INIT: ("网格首次构建", LogLevel.INFO),
    StrategyLogType.GRID_REBUILD: ("网格中枢移位重建", LogLevel.INFO),
    StrategyLogType.GRID_REBUILD_FAILED: ("网格重建失败", LogLevel.ERROR),

    # 订单
    StrategyLogType.ORDER_OPEN_FILLED: ("开仓成交", LogLevel.INFO),
    StrategyLogType.ORDER_CLOSE_FILLED: ("平仓成交", LogLevel.INFO),
    StrategyLogType.ORDER_CANCELED: ("订单撤销", LogLevel.INFO),
    StrategyLogType.ORDER_REFILL: ("补层挂单", LogLevel.INFO),

    # 止盈 / 劣仓
    StrategyLogType.TP_ADJUST: ("劣仓止盈调整", LogLevel.INFO),
    StrategyLogType.BAD_POS_SCAN: ("劣仓巡检", LogLevel.INFO),

    # 风控 / 趋势
    StrategyLogType.RISK_TRIGGER: ("账户风险过高触发停止", LogLevel.ERROR),
    StrategyLogType.H4_TREND: ("H4强趋势触发撤单", LogLevel.WARNING),
    StrategyLogType.STOP_LOSS: ("触发止损", LogLevel.ERROR),

    # 异常
    StrategyLogType.EXCEPTION: ("策略运行异常", LogLevel.ERROR),
}