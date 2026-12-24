# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Callable, Optional, Tuple

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.enums.grid_enums import GridConst, GridImbalanceShift, GridMode, ShiftDir
from alpha_chain_x.models.enums.strategy_enums import (
    H4_TREND_CHECK_INTERVAL,
    AdxTrendStrength,
    MidShiftConfig,
    ShiftSignal,
    TrendState,
)
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import ADXResult, SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.strategy.grid_models import ShiftState, TrendRegimeResult, get_grid_tier_by_adx


class GridRuleService:
    """
    网格策略规则决策服务
    中线移位判定、反向移位衰减、同向计数、清逆势单规则、开仓权限校验
    """
    def __init__(self, logger: UvicLogger, debug_dump: Callable[[str], None], periodic_log: Callable[[str], None]):
        self.logger = logger
        self._shift_state: ShiftState = ShiftState()
        self.log_index = 0
        self.debug_dump = debug_dump
        self.periodic_log = periodic_log

    def check_grid_open_allowed(
        self,
        side: PositionSide,
        adx_full: ADXResult,
    ) -> tuple[bool, Optional[str]]:
        adx_val = adx_full.adx
        plus_di, minus_di = adx_full.plus_di, adx_full.minus_di

        # 1. 极端趋势优先拦截（fail-fast）
        if adx_val >= AdxTrendStrength.VERY_STRONG_TREND:
            return False, f"极端衰竭趋势(ADX={adx_val:.2f})，全局禁止新开仓，side={side.value}"

        # 2. 强趋势区间，校验DI差值与逆势开仓
        if AdxTrendStrength.WEAK_TREND <= adx_val < AdxTrendStrength.VERY_STRONG_TREND:
            if abs(plus_di - minus_di) < GridConst.DI_GAP_THRESHOLD:
                return True, None

            trend_is_long = plus_di > minus_di
            if (trend_is_long and side == PositionSide.SHORT) or (not trend_is_long and side == PositionSide.LONG):
                msg = f"强趋势(ADX={adx_val:.2f})，逆势侧禁止新开加仓，side={side.value}"
                return False, msg

        return True, None

    def decide_mid_shift(
        self,
        current_price: Decimal,
        center_price: Decimal,
        indicators: SymbolIndicators,
    ) -> ShiftSignal:
        try:
            h1 = indicators.h1
            h4 = indicators.h4
            atr_1h = h1.ATR
            atr_1h_avg = h1.ATR_AVG
            atr_4h_avg = h4.ATR_AVG
            adx_4h = h4.adx

            if atr_1h_avg <= DECIMAL_ZERO or atr_4h_avg <= DECIMAL_ZERO:
                self.logger.debug(f"atr数据错误:{atr_1h_avg}: {atr_4h_avg}")
                return ShiftSignal.NO_SHIFT

            if adx_4h >= Decimal(AdxTrendStrength.VERY_STRONG_TREND.value):
                self.logger.info(f"极端ADX冻结中线移位 {adx_4h:.2f}")
                return ShiftSignal.NO_SHIFT

            price_diff = abs(current_price - center_price)
            break_4h_thr = MidShiftConfig.BREAK_MULTI_4H.value * atr_4h_avg
            reset_4h_thr = MidShiftConfig.RESET_MULTI_4H.value * atr_4h_avg
            vol_1h_thr = MidShiftConfig.VOL_MULTI_1H.value * atr_1h_avg

            cond_4h_diff = price_diff >= break_4h_thr
            cond_1h_vol = atr_1h >= vol_1h_thr
            big_move = price_diff >= reset_4h_thr

            msg = (
                f"中线判断：当前价格:{current_price},中线价格:{center_price},x={price_diff/atr_4h_avg:.2f} 价差{price_diff} 4H阈值{break_4h_thr} "
                f"1H_ATR:{atr_1h} avg:{atr_1h_avg} vol阈值{vol_1h_thr} log_index:{self.log_index} "
                f"cond_4h_diff:{cond_4h_diff} cond_1h_vol:{cond_1h_vol} big_move:{big_move}"
            )
            self.periodic_log(msg)

            if not cond_4h_diff:
                return ShiftSignal.NO_SHIFT
            if not (cond_1h_vol or big_move):
                return ShiftSignal.NO_SHIFT

            self.logger.info("=====触发中线双向确认移位=====")
            self.logger.info(msg)
            break_grid_num = int(price_diff / break_4h_thr)
            curr_dir = ShiftDir.UP if current_price > center_price else ShiftDir.DOWN

            if self._shift_state.dir in (curr_dir, ShiftDir.NONE):
                self._handle_same_dir_shift(curr_dir, break_grid_num, indicators)
            else:
                self._calc_reverse_shift_decay(break_grid_num, adx_4h)
    
            return ShiftSignal.SHIFT

        except Exception as e:
            self.logger.error(f"{self.logger.name} judge_shift_action error: {e}")
            return ShiftSignal.NO_SHIFT

    def judge_trend_regime(self, indicators: SymbolIndicators) -> TrendRegimeResult:
        adx_res = indicators.h4.adx_result
        adx_val = adx_res.adx
        plus_di = adx_res.plus_di
        minus_di = adx_res.minus_di
        di_diff_abs = abs(plus_di - minus_di)

        if adx_val < AdxTrendStrength.NO_TREND:
            state = TrendState.NO_TREND
            reason = f"ADX {adx_val:.2f} < {AdxTrendStrength.NO_TREND}，无趋势震荡"
        elif adx_val < AdxTrendStrength.WEAK_TREND:
            state = TrendState.WEAK_TREND
            reason = f"{AdxTrendStrength.NO_TREND} ≤ ADX {adx_val:.2f} < {AdxTrendStrength.WEAK_TREND}，弱趋势"
        elif adx_val < AdxTrendStrength.STRONG_TREND:
            state = TrendState.STRONG_TREND
            reason = f"{AdxTrendStrength.WEAK_TREND} ≤ ADX {adx_val:.2f} < {AdxTrendStrength.STRONG_TREND}，强趋势"
        elif adx_val < AdxTrendStrength.VERY_STRONG_TREND:
            state = TrendState.VERY_STRONG_TREND
            reason = f"{AdxTrendStrength.STRONG_TREND} ≤ ADX {adx_val:.2f} < {AdxTrendStrength.VERY_STRONG_TREND}，极强趋势"
        else:
            state = TrendState.EXTREME_TREND
            reason = f"ADX {adx_val:.2f} ≥ {AdxTrendStrength.VERY_STRONG_TREND}，极端趋势"

        # DI差值过小，覆盖为弱趋势（假趋势保护）
        if di_diff_abs < GridConst.DI_GAP_THRESHOLD:
            state = TrendState.WEAK_TREND
            reason = f"ADX={adx_val:.2f}但DI差值过小({di_diff_abs:.2f})，判定为假趋势"

        return TrendRegimeResult(
            state=state,
            adx=adx_val,
            plus_di=plus_di,
            minus_di=minus_di,
            di_diff_abs=di_diff_abs,
            reason=reason,
        )

    def _handle_same_dir_shift(self, curr_dir: ShiftDir, break_num: int, indicators: SymbolIndicators) -> None:
        adx_4h = indicators.h4.adx
        tier = get_grid_tier_by_adx(adx_4h)
        max_cnt = tier.max_shift_cnt
        self._shift_state.dir = curr_dir
        self._shift_state.cnt = min(self._shift_state.cnt + break_num, max_cnt)
        self.logger.info(f"同向移位计数更新：{self._shift_state.cnt}/{max_cnt}")

    def _calc_reverse_shift_decay(self, reverse_grid_num: int, adx_4h: Decimal) -> tuple[int, ShiftDir]:
        old_cnt, curr_dir = self._shift_state.cnt, self._shift_state.dir
        if curr_dir == ShiftDir.NONE or old_cnt <= 0:
            return 0, ShiftDir.NONE

        new_cnt = old_cnt
        no_trend = Decimal(str(AdxTrendStrength.NO_TREND))
        weak_trend = Decimal(str(AdxTrendStrength.WEAK_TREND))

        if adx_4h < no_trend:
            new_cnt = 0
        elif no_trend <= adx_4h < weak_trend:
            new_cnt = max(old_cnt - 1, 0) if reverse_grid_num == 1 else 0
        else:
            if reverse_grid_num >= 2:
                new_cnt = max(old_cnt - 1, 0)

        final_cnt = max(new_cnt, 0)
        final_dir = curr_dir if final_cnt > 0 else ShiftDir.NONE
        self.logger.info(f"反向衰减：old={old_cnt}, new={final_cnt}, dir={final_dir.name}")
        self._shift_state.cnt = final_cnt
        self._shift_state.dir = final_dir
        return final_cnt, final_dir

    def is_allow_rebuild(
        self,
        curr_shift_dir: ShiftDir,
        last_rebuild_ts: int,
        now_ts: int,
        is_rebuilding: bool,
    ) -> bool:
        if is_rebuilding:
            self.logger.info("网格重建执行中，跳过")
            return False

        last_dir = self._shift_state.dir
        if last_dir == ShiftDir.NONE or curr_shift_dir == last_dir:
            self.debug_dump(f"同向重建：last_dir:{last_dir}, curr_dir:{curr_shift_dir}")
            return True

        diff_sec = now_ts - last_rebuild_ts
        allow = diff_sec >= GridConst.REBUILD_INTERVAL
        # if not allow:
        #     self.logger.info(f"反向重建冷却不足 {diff_sec}s")

        return allow

    def cal_next_step(
        self,
        step: Decimal,
        long_position_count: int,
        short_position_count: int,
    ) -> Decimal:
        diff = abs(long_position_count - short_position_count)
        shift_enum = GridImbalanceShift.get_shift_by_diff(diff)
        coeff = shift_enum.value["shift_coeff"]
        effective_step = step * coeff
        self.logger.debug(
            "cal_next_step calc done | "
            f"step={str(step)} long_pos_cnt={long_position_count} short_pos_cnt={short_position_count} "
            f"diff={diff} shift_level={shift_enum.name} shift_coeff={str(coeff)} effective_step={str(effective_step)}"
        )
        return effective_step

    def calc_shift_direction(
        self,
        current_price: Decimal,
        center_price: Decimal,
        indicators: SymbolIndicators,
    ) -> ShiftDir:
        """
        计算网格倾斜方向，带4h ATR滞回防抖
        :param current_price: 当前价格
        :param center_price: 网格中轴价格
        :param indicators: K线指标容器，取h4.ATR
        :return: 防抖后的curr_shift_dir
        """
        shift_offset = indicators.h4.ATR * GridConst.SHIFT_HYSTERESIS_MULTIPLIER_DEFAULT

        upper_threshold = center_price + shift_offset
        lower_threshold = center_price - shift_offset
        last_dir = self._shift_state.dir

        if last_dir == ShiftDir.NONE:
            # 首次初始化，无历史方向，直接对比中轴
            curr_shift_dir = ShiftDir.UP if current_price > center_price else ShiftDir.DOWN
        else:
            if current_price > upper_threshold:
                curr_shift_dir = ShiftDir.UP
            elif current_price < lower_threshold:
                curr_shift_dir = ShiftDir.DOWN
            else:
                curr_shift_dir = last_dir

        return curr_shift_dir

    def get_opposite_clean_side_and_mode(self, adx_res: ADXResult) -> Tuple[PositionSide, GridMode]:
        plus_di_val = adx_res.plus_di
        minus_di_val = adx_res.minus_di
        if plus_di_val > minus_di_val:
            clear_side = PositionSide.SHORT
            grid_mode = GridMode.SINGLE_LONG
        else:
            clear_side = PositionSide.LONG
            grid_mode = GridMode.SINGLE_SHORT

        return clear_side, grid_mode

    def is_h4_trend_check_due(self, current_ts: int) -> bool:
        try:
            _shift_state = self._shift_state
            cool_down_seconds = current_ts - _shift_state.last_close_opposite_ts
            self.debug_dump(
                f"检查是否需要检查4H趋势，冷却秒数={cool_down_seconds}, 阈值={H4_TREND_CHECK_INTERVAL}"
            )
            if cool_down_seconds >= H4_TREND_CHECK_INTERVAL:
                self._shift_state.last_close_opposite_ts = current_ts
                return True

            return False
        except Exception as e:
            self.logger.error(f"获取4H趋势检查冷却时间失败: {str(e)}")
            return False

    def calc_h4_trend_cancel(
        self,
        regime: TrendRegimeResult,
    ) -> Tuple[bool, Optional[PositionSide]]:
        res = regime
        match res.state:
            case TrendState.STRONG_TREND:
                clear_side = PositionSide.SHORT if res.plus_di > res.minus_di else PositionSide.LONG
                self.logger.info(f"[H4趋势撤单] {res.reason}，清理逆势挂单方向: {clear_side.value}")
                return True, clear_side

            case TrendState.VERY_STRONG_TREND | TrendState.EXTREME_TREND:
                self.logger.info(f"[H4趋势撤单] {res.reason}，停止新增")
                return True, None

            case _:
                return False, None

    def check_h4_trend_rebuild(
        self,
        was_strong_trend: bool,
        regime: TrendRegimeResult,
    ) -> bool:
        res = regime
        match res.state:
            case TrendState.NO_TREND | TrendState.WEAK_TREND:
                if was_strong_trend:
                    if res.adx < GridConst.TREND_REBUILD_ADX_THRESHOLD:
                        self.logger.info(f"[H4趋势回落重建] {regime}，重新建立网格")
                        return True
                return False

            case _:
                # 还在强趋势，不做回落重建
                return False
