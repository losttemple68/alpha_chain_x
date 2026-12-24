# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from enum import Enum, StrEnum
from alpha_chain_x.core.enums import BaseEnum


class GridFundRatio:
    # 默认均衡模式 HEDGE_ONLY 基础
    BALANCE_LONG = Decimal("0.5")
    BALANCE_SHORT = Decimal("0.5")


class GridConst:
    """
    网格策略 - 静态常量配置
    """
    # ===================== 基础挂单配置 ===================== 
    GLOBAL_SAFE_RATIO = Decimal("1.0")          # 总资金预留20%缓冲
    ORDER_ALLOC_RATIO = Decimal("0.7")          # 安全资金中75%用于开仓，25%留给持仓浮亏

    # ===================== 持仓档位数量风控 =====================
    MAX_LONG_OPEN       =   1                   # 多方向最大挂单数
    MAX_SHORT_OPEN      =   1                   # 空方向最大挂单数
    SINGLE_MAX_HOLD_OFFSET     =   1            # 单边最大持仓数偏移量

    # ===================== 价格重建阈值 =====================
    REBUILD_THRESHOLD = Decimal("1.5")          # 价格偏离重建阈值, 固定步长
    SHIFT_HYSTERESIS_MULTIPLIER_DEFAULT = Decimal("0.35")   # 网格倾斜滞回系数，滞回带宽 = 4h_ATR * shift_hysteresis_multiplier

    # ===================== 保证金风险阈值 =====================
    WARNING_RATIO     = Decimal("0.2")          # 预警保证金率
    DANGER_RATIO      = Decimal("0.1")          # 危险保证金率
    NO_POSITION_RISK_RATE = Decimal("999999")   # 无持仓风险率标记

    # ===================== 策略运行时间 =====================
    LOOP_INTERVAL     = 10                      # 主循环轮询间隔（秒）
    REBUILD_INTERVAL  = 3600 * 4                # 网格重建冷却时间（秒） 冷却仅限制反向移位，同向移位不受限
    OPPOSITE_CLOSE_COOLDOWN = 3600 * 4          # 逆势挂单清理冷却(秒)

    DI_GAP_THRESHOLD    = Decimal("8.0")        # 
    # ===================== 1小时K线暴涨暴跌阈值 =====================
    PULSE_THRESHOLD_1H = Decimal("0.02")

    # ===================== 风控参数 =====================
    MAX_SHIFT_COUNT = 3                         # 最大移位次数,超过则强平最远侧劣仓
    TREND_REBUILD_ADX_THRESHOLD = 30            # 网格重建时，ADX高于该值，则进行重建 
    # ===================== 下单参数 =====================
    ORDER_PRICE_OFFSET_RATIO = Decimal("0.5")   # 网格重建的时候，如果该位置上的价格和重建的价格差小于该系数，则在远于该价格的位置挂开仓订单
    GRID_FIRST_ORDER_OFFSET = Decimal("5")      # 创建网格时，第一个网格的开仓价格偏移量
    DEV_RATION = Decimal("0.3")                 # 价格偏离系数，两笔挂订单之间的价格差，如果小于步长*DEV_RATION，则不进行补单
    BAD_POS_SCAN_INTERVAL   = 20 * 60           # 超时扫描间隔（秒）
    SPOT_CLOSE_OFFSET_COEFF = Decimal("0.25")   # 现货 close 额外偏移比例
    # ===================== 调试 =====================
    LOOP_REPORT_INTERVAL = 50


class GridMode(BaseEnum, StrEnum):
    HEDGE_ONLY = "HEDGE_ONLY"           # 仅对冲网格
    SINGLE_LONG = "SINGLE_LONG"         # 仅单边多
    SINGLE_SHORT = "SINGLE_SHORT"       # 仅单边空


class ShiftDir(StrEnum):
    UP = "UP"                           # 价格高于中枢，中枢要上移，空单劣仓
    DOWN = "DOWN"                       # 价格低于中枢，中枢要下移，多单劣仓
    NONE = "NONE"


class GridImbalanceShift(Enum):
    BALANCE = {"imbalance_diff": 0, "shift_coeff": Decimal("1")}
    HEAVY_1 = {"imbalance_diff": 1, "shift_coeff": Decimal("1")}
    HEAVY_2 = {"imbalance_diff": 2, "shift_coeff": Decimal("1")}
    HEAVY_3 = {"imbalance_diff": 3, "shift_coeff": Decimal("1.5")}
    HEAVY_4 = {"imbalance_diff": 4, "shift_coeff": Decimal("2")}
    HEAVY_5 = {"imbalance_diff": 5, "shift_coeff": Decimal("3")}
    HEAVY_6 = {"imbalance_diff": 5, "shift_coeff": Decimal("4")}

    @classmethod
    def get_shift_by_diff(cls, imbalance_diff: int) -> "GridImbalanceShift":
        candidates = sorted(cls, key=lambda x: x.value["imbalance_diff"], reverse=True)
        for shift in candidates:
            if imbalance_diff >= shift.value["imbalance_diff"]:
                return shift

        return cls.BALANCE


class OrderSnapRemark(StrEnum):
    APPEND_FARTHEST_OPEN_ORDER = "APPEND_FARTHEST_OPEN_ORDER"
    FILLED_PLACE_TP_CLOSE = "FILLED_PLACE_TP_CLOSE"
    REBUILD_TP_PENDING = "REBUILD_TP_PENDING"
    CANCEL_OPEN_PENDING_ORDERS = "CANCEL_OPEN_PENDING_ORDERS"
    CANCEL_TP_FOR_BAD_POS = "CANCEL_TP_FOR_BAD_POS"
    CANCEL_OPEN_FOR_REPLACE = "CANCEL_OPEN_FOR_REPLACE"
    INIT_LONG_GRID_ORDERS = "INIT_LONG_GRID_ORDERS"
    INIT_SHORT_GRID_ORDERS = "INIT_SHORT_GRID_ORDERS"
    ORDER_FILLED_CALLBACK = "ORDER_FILLED_CALLBACK"
    REFILL_GRID_SLOT = "MERGE_CLOSE_ORDER"

    @property
    def desc(self) -> str:
        mapping = {
            self.APPEND_FARTHEST_OPEN_ORDER: "补一张同方向开仓单",
            self.FILLED_PLACE_TP_CLOSE: "成交后挂止盈平仓单",
            self.REBUILD_TP_PENDING: "劣仓止盈单批量重建",
            self.CANCEL_TP_FOR_BAD_POS: "劣仓调整，取消原有止盈平仓单",
            self.CANCEL_OPEN_PENDING_ORDERS: "趋势判定，清理多空开仓订单",
            self.CANCEL_OPEN_FOR_REPLACE: "档位置换，取消远端开仓挂单，准备重新挂新档位",
            self.INIT_LONG_GRID_ORDERS: "初始化多头网格档位挂单",
            self.INIT_SHORT_GRID_ORDERS: "初始化空头网格档位挂单",
            self.ORDER_FILLED_CALLBACK: "订单成交回调触发",
            self.REFILL_GRID_SLOT: "平仓后恢复对称档位"
        }
        return mapping[self]
    