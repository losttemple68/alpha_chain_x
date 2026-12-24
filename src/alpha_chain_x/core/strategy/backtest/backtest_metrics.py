# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from decimal import Decimal
from typing import List
import numpy as np

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import EquityCurve
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestReport
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class BacktestMetrics:
    """回测指标计算器"""

    @staticmethod
    def generate_report(equity_curve: EquityCurve) -> BacktestReport:
        """从完整权益曲线生成回测报告"""
        
        snapshots = equity_curve.snapshots
        initial_capital = equity_curve.initial_capital

        if not snapshots:
            return BacktestReport(
                start_time=None,
                end_time=None,
                initial_equity=initial_capital,
                final_equity=initial_capital,
                total_return_pct=DECIMAL_ZERO,
                annual_return_pct=DECIMAL_ZERO,
                daily_return_pct=DECIMAL_ZERO,
                long_realized_pnl=DECIMAL_ZERO,
                short_realized_pnl=DECIMAL_ZERO,
                total_realized_pnl=DECIMAL_ZERO,
                long_unrealized_pnl=DECIMAL_ZERO,
                short_unrealized_pnl=DECIMAL_ZERO,
                total_unrealized_pnl=DECIMAL_ZERO,
                total_fee=DECIMAL_ZERO,
                total_funding_fee=DECIMAL_ZERO,
                max_drawdown_pct=DECIMAL_ZERO,
                max_drawdown_recovery_days=0,
                annual_volatility_pct=DECIMAL_ZERO,
                max_consecutive_loss=0,
                sharpe_ratio=DECIMAL_ZERO,
                calmar_ratio=DECIMAL_ZERO,
                return_drawdown_ratio=DECIMAL_ZERO,
                win_rate_pct=DECIMAL_ZERO,
                profit_factor=DECIMAL_ZERO,
                trade_count=0
            )

        # 账户权益序列
        equities: List[float] = [
            float(initial_capital + snap.total_pnl)
            for snap in snapshots
        ]
        timestamps: List[int] = [snap.timestamp for snap in snapshots]
        try:
            start_time = datetime.fromtimestamp(timestamps[0] / 1000)
            end_time = datetime.fromtimestamp(timestamps[-1] / 1000)
        except:
            start_time = None
            end_time = None

        initial = equities[0]
        final = equities[-1]

        # 收益率
        total_return = (final / initial) - 1

        # 回测天数
        if len(timestamps) < 2:
            days = 1.0
        else:
            days = (timestamps[-1] - timestamps[0]) / 86400 or 1.0

        annual_return = total_return * (365 / days)
        daily_return = total_return / days

        # 风险指标
        max_dd_pct, max_dd_days = BacktestMetrics.calc_max_drawdown(equities, timestamps)
        annual_vol = BacktestMetrics.calc_annual_vol(equities)
        max_consec = BacktestMetrics.calc_max_consec_down(equities)
        sharpe = BacktestMetrics.calc_sharpe(equities)

        calmar = annual_return / abs(max_dd_pct) if max_dd_pct != 0 else 0.0
        return_dd_ratio = annual_return / abs(max_dd_pct) if max_dd_pct != 0 else 0.0

        # 最后一条快照（取最终状态）
        last = snapshots[-1]

        # ===================== 多空盈亏 + 费用 =====================
        long_realized = last.long_realized_pnl
        short_realized = last.short_realized_pnl
        total_realized = last.total_realized_pnl

        long_unrealized = last.long_unrealized_pnl
        short_unrealized = last.short_unrealized_pnl
        total_unrealized = last.total_unrealized_pnl

        total_fee = last.total_fee
        total_funding = last.total_funding_fee

        # 交易统计
        trade_count = last.total_trade_count

        # 快照无法计算，默认 0
        win_rate = 0.0
        profit_factor = 0.0

        # ===================== 构建报告 =====================
        return BacktestReport(
            start_time=start_time,
            end_time=end_time,
            # 收益
            initial_equity=initial_capital,
            final_equity=round(Decimal(str(final)), 2),
            total_return_pct=round(Decimal(str(total_return * 100)), 2),
            annual_return_pct=round(Decimal(str(annual_return * 100)), 2),
            daily_return_pct=round(Decimal(str(daily_return * 100)), 4),

            # 多空盈亏
            long_realized_pnl=long_realized,
            short_realized_pnl=short_realized,
            total_realized_pnl=total_realized,
            long_unrealized_pnl=long_unrealized,
            short_unrealized_pnl=short_unrealized,
            total_unrealized_pnl=total_unrealized,

            # 费用
            total_fee=total_fee,
            total_funding_fee=total_funding,

            # 风险
            max_drawdown_pct=round(Decimal(str(max_dd_pct * 100)), 2),
            max_drawdown_recovery_days=max_dd_days,
            annual_volatility_pct=round(Decimal(str(annual_vol * 100)), 2),
            max_consecutive_loss=max_consec,

            # 风险收益比
            sharpe_ratio=round(Decimal(str(sharpe)), 2),
            calmar_ratio=round(Decimal(str(calmar)), 2),
            return_drawdown_ratio=round(Decimal(str(return_dd_ratio)), 2),

            # 交易
            win_rate_pct=round(Decimal(str(win_rate * 100)), 2),
            profit_factor=round(Decimal(str(profit_factor)), 2),
            trade_count=trade_count
        )

    @staticmethod
    def calc_max_drawdown(equities: List[float], timestamps: List[int]) -> tuple[float, int]:
        """
        修复：毫秒时间戳 → 秒
        彻底解决 242 天问题
        """
        if len(equities) < 2:
            return 0.0, 0

        max_dd = 0.0
        peak = equities[0]
        peak_ts = timestamps[0]
        max_days = 0

        for i, val in enumerate(equities):
            current_ts = timestamps[i]

            if val > peak:
                peak = val
                peak_ts = current_ts

            dd = (val / peak) - 1
            if dd < max_dd:
                max_dd = dd

                # 毫秒 → 秒
                peak_s = peak_ts / 1000
                curr_s = current_ts / 1000
                max_days = int((curr_s - peak_s) / 86400)
                max_days = max(max_days, 0)

        return max_dd, max_days

    @staticmethod
    def calc_annual_vol(equities: List[float]) -> float:
        returns = [equities[i] / equities[i-1] - 1 for i in range(1, len(equities))]
        return np.std(returns) * np.sqrt(252) if len(returns) > 1 else 0.0

    @staticmethod
    def calc_sharpe(equities: List[float]) -> float:
        returns = [equities[i] / equities[i-1] - 1 for i in range(1, len(equities))]
        if not returns:
            return 0.0
        std = np.std(returns)
        return np.mean(returns) / std * np.sqrt(252) if std != 0 else 0.0

    @staticmethod
    def calc_max_consec_down(equities: List[float]) -> int:
        current, max_consec = 0, 0
        for i in range(1, len(equities)):
            current = current + 1 if equities[i] < equities[i-1] else 0
            max_consec = max(max_consec, current)

        return max_consec