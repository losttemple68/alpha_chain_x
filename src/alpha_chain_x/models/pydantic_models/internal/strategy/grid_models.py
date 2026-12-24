# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
import json
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.grid_enums import ShiftDir
from alpha_chain_x.models.enums.strategy_enums import AdxTrendStrength, TrendState
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class ShiftRule(BaseModel):
    atr_threshold_multi: Decimal    # 动态ATR偏离阈值倍数


ADX_ATR_MULTI_MAP = {
    AdxTrendStrength.NO_TREND: ShiftRule(             # 25
        atr_threshold_multi=Decimal("0.5")
    ),
    AdxTrendStrength.WEAK_TREND: ShiftRule(           # 40
        atr_threshold_multi=Decimal("1.0")
    ),
    AdxTrendStrength.STRONG_TREND: ShiftRule(         # 60
        atr_threshold_multi=Decimal("1.0")
    ),
    AdxTrendStrength.VERY_STRONG_TREND: ShiftRule(    # 70
        atr_threshold_multi=Decimal("0.5")
    ),
    AdxTrendStrength.MAX_ADX_VALUE: ShiftRule(        # 100
        atr_threshold_multi=Decimal("999")            # 禁止位移
    ),
}


def get_atr_shift_rule(adx_val: Decimal) -> ShiftRule:
    adx = int(adx_val)
    if adx < AdxTrendStrength.NO_TREND.value:
        pair = ADX_ATR_MULTI_MAP[AdxTrendStrength.NO_TREND]
    elif adx < AdxTrendStrength.WEAK_TREND.value:
        pair = ADX_ATR_MULTI_MAP[AdxTrendStrength.WEAK_TREND]
    elif adx < AdxTrendStrength.STRONG_TREND.value:
        pair = ADX_ATR_MULTI_MAP[AdxTrendStrength.STRONG_TREND]
    elif adx < AdxTrendStrength.VERY_STRONG_TREND.value:
        pair = ADX_ATR_MULTI_MAP[AdxTrendStrength.VERY_STRONG_TREND]
    else:
        pair = ADX_ATR_MULTI_MAP[AdxTrendStrength.MAX_ADX_VALUE]

    return pair


class ShiftState:
    dir: ShiftDir                  # 当前持续累积的移位方向：UP / DOWN / NONE
    cnt: int                       # 同向移位累计计数（有上限，受ADX档位max_shift_cnt控制）
    last_close_opposite_ts: int    # 上一次执行逆势单清理的时间戳，用于4H趋势检查冷却

    def __init__(self):
        self.dir: ShiftDir = ShiftDir.NONE
        self.cnt: int = 0
        self.last_close_opposite_ts: int = 0    # 初始时间戳0


class GridTier(BaseModel):
    reverse_levels: int    # 逆势挂单档数
    trend_levels: int      # 顺势挂单档数
    max_shift_cnt: int     # 移位止损上限计数


ADX_GRID_TIER_MAP = {
    AdxTrendStrength.NO_TREND: GridTier(reverse_levels=3, trend_levels=3, max_shift_cnt=3),
    AdxTrendStrength.WEAK_TREND: GridTier(reverse_levels=2, trend_levels=3, max_shift_cnt=2),
    AdxTrendStrength.STRONG_TREND: GridTier(reverse_levels=1, trend_levels=2, max_shift_cnt=1),
}


def get_grid_tier_by_adx(adx_val: Decimal) -> GridTier:
    """根据ADX数值匹配对应网格Tier配置"""
    if adx_val < AdxTrendStrength.NO_TREND:
        return ADX_GRID_TIER_MAP[AdxTrendStrength.NO_TREND]
    elif adx_val < AdxTrendStrength.WEAK_TREND:
        return ADX_GRID_TIER_MAP[AdxTrendStrength.WEAK_TREND]
    return ADX_GRID_TIER_MAP[AdxTrendStrength.STRONG_TREND]


def split_tier_levels(trend_dir: ShiftDir, tier: GridTier) -> tuple[int, int]:
    """
    根据当前趋势方向拆分出多、空挂单档位数量
    :param trend_dir: shift_state.dir 趋势方向
    :param tier: ADX匹配到的网格基础配置
    :return: (long_count, short_count)
    """
    if trend_dir == ShiftDir.UP:
        # 上涨：多顺势，空逆势
        return tier.trend_levels, tier.reverse_levels
    elif trend_dir == ShiftDir.DOWN:
        # 下跌：空顺势，多逆势
        return tier.reverse_levels, tier.trend_levels
    # 无趋势，多空对称
    return tier.trend_levels, tier.reverse_levels


class TrendRegimeResult(BaseModel):
    state: TrendState
    adx: float
    plus_di: float
    minus_di: float
    di_diff_abs: float
    reason: str = ""


class TpAdjustTask(BaseModel):
    order_id: str
    client_order_id: str
    new_tp: Decimal
    total_qty: Decimal
    create_ts: int = Field(description="任务创建时间戳")

    def to_redis_dict(self) -> dict:
        d = self.model_dump()
        d["new_tp"] = str(d["new_tp"])
        d["total_qty"] = str(d["total_qty"])
        return d

    def to_redis_json(self) -> str:
        return json.dumps(self.to_redis_dict(), ensure_ascii=False)

    @classmethod
    def from_redis_dict(cls, data: dict) -> "TpAdjustTask":
        data["new_tp"] = Decimal(data["new_tp"])
        data["total_qty"] = Decimal(data["total_qty"])
        return cls.model_validate(data)

    @classmethod
    def from_redis_json(cls, raw: str) -> "TpAdjustTask":
        return cls.from_redis_dict(json.loads(raw))


class RefillRepostTask(BaseModel):
    order_id: str
    open_price: Decimal

    def to_redis_dict(self) -> dict:
        d = self.model_dump()
        d["open_price"] = str(d["open_price"])
        return d

    def to_redis_json(self) -> str:
        return json.dumps(self.to_redis_dict(), ensure_ascii=False)

    @classmethod
    def from_redis_dict(cls, data: dict) -> "RefillRepostTask":
        data["open_price"] = Decimal(data["open_price"])
        return cls.model_validate(data)

    @classmethod
    def from_redis_json(cls, raw: str) -> "RefillRepostTask":
        return cls.from_redis_dict(json.loads(raw))


class GridRuntimeState(BaseSchema):
    """网格运行期可变状态（由策略持有，Store 负责持久化）"""
    center_price: Decimal = Field(default=DECIMAL_ZERO)
    last_rebuild_ts: int = Field(default=0)
    tp_adjust_tasks: list[TpAdjustTask] = Field(default_factory=list)
    refill_tasks: list[RefillRepostTask] = Field(default_factory=list)


class GridProfile(BaseModel):
    """网格参数画像：spacing = k × 1H_ATR_AVG，带风控限幅与兜底"""
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_type: ProductType
    atr_multiplier: Decimal = Field(..., description="spacing = k × 1H_ATR_AVG")
    min_spacing: Decimal = Field(..., description="步长下限，需覆盖双边手续费+滑点")
    max_spacing: Decimal = Field(..., description="步长上限，防止极端行情锁死资金")
    default_spacing: Decimal = Field(..., description="ATR_AVG 无效时的兜底步长")


SPOT_GRID_PROFILE = GridProfile(
    product_type=ProductType.SPOT,
    atr_multiplier=Decimal("0.8"),
    min_spacing=Decimal("200"),
    max_spacing=Decimal("3000"),
    default_spacing=DECIMAL_ZERO,   # 跑回测初始化时可能无效ATR，
)

USDT_FUTURES_GRID_PROFILE = GridProfile(
    product_type=ProductType.USDT_FUTURES,
    atr_multiplier=Decimal("0.5"),
    min_spacing=Decimal("200"),
    max_spacing=Decimal("2500"),
    default_spacing=DECIMAL_ZERO,
)

GRID_PROFILE_MAP: dict[ProductType, GridProfile] = {
    ProductType.SPOT: SPOT_GRID_PROFILE,
    ProductType.USDT_FUTURES: USDT_FUTURES_GRID_PROFILE,
}