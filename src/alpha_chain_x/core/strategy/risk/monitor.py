# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from decimal import Decimal
import asyncio
from typing import TYPE_CHECKING, List, Optional

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.grid_enums import GridConst
from alpha_chain_x.models.enums.consts import RiskLevel
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import PositionRiskQuery
from alpha_chain_x.models.pydantic_models.internal.exchange.order import PositionRisk
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType, QuoteCoin
from alpha_chain_x.models.pydantic_models.internal.strategy.stats import PositionStats

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy


class RiskMonitor:
    def __init__(self, strategy: BaseTradingStrategy):
        self.strategy = strategy
        self.logger = strategy.logger
        self.stop_event = asyncio.Event()

        self._position_risk: List[PositionRisk] = []
        self.check_interval = 120           # 风控轮询间隔，单位：秒
        self.task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        self.task = self.strategy.spawn(
            self._run(),
            name=f"risk_monitor_{self.strategy.strategy_id}",
        )
        self.logger.info("风控监控后台任务已创建（已挂靠 strategy）")

    async def _run(self) -> None:
        self.logger.info(f"启动风控检查后台循环，间隔：{self.check_interval}(秒)")
        while not self.stop_event.is_set():
            try:
                if self.strategy.product_type == ProductType.SPOT:
                    self._position_risk = await self._calc_spot_position_risks()
                elif self.strategy.product_type == ProductType.USDT_FUTURES:
                    await self._query_current_positions()
            except asyncio.CancelledError:
                self.logger.info("风控循环收到取消，退出")
                raise
            except Exception as e:
                self.logger.error(f"单次仓位查询异常: {e}")

            try:
                await asyncio.wait_for(
                    self.stop_event.wait(), timeout=self.check_interval
                )
                break
            except asyncio.TimeoutError:
                continue   

    def get_position_risk_by_side(self, side: PositionSide) -> Optional[PositionRisk]:
        """按持仓方向获取仓位风险信息"""
        for pos in self._position_risk:
            if pos.position_side == side:
                return pos
        return None

    async def _query_current_positions(self) -> None:
        try:
            config = PositionRiskQuery(
                api_key=self.strategy.api_info.api_key,
                strategy_id=self.strategy.strategy_id,
                symbol=self.strategy.symbol,
                product_type=self.strategy.product_type,
            )
            await self.strategy._connector.get_position_risk(config)

        except Exception as e:
            self.logger.exception(f"风控查询仓位异常: {e}")

    def on_position_risk_update(self, data: List[PositionRisk]) -> None:
        """仓位风险更新回调，接收交易所推送/查询返回的仓位列表"""
        self._position_risk = data or []

    async def stop(self) -> None:
        """停止风控监控任务，等待后台循环退出"""
        self.stop_event.set()
        self.logger.info("已发送风控停止信号")

    async def _calc_spot_position_risks(self) -> List[PositionRisk]:
        om = self.strategy.order_manager
        mark_price = await self.strategy.get_current_market_price()      
        risks: List[PositionRisk] = []

        for side in (PositionSide.LONG, PositionSide.SHORT):
            qty = om.get_active_open_position_quantity(side)
            avg_price = om.calculate_position_avg_price(side)
            risk = self._build_spot_risk(side, qty, avg_price, mark_price)
            if risk is not None:
                risks.append(risk)
        return risks   

    def _build_spot_risk(
        self,
        position_side: PositionSide,
        qty: Decimal,
        avg_price: Decimal,
        mark_price: Decimal,
    ) -> Optional[PositionRisk]:
        if qty <= DECIMAL_ZERO or avg_price <= DECIMAL_ZERO:
            return None
        return PositionRisk(
            symbol=self.strategy.symbol,
            position_side=position_side,
            position_amt=qty,
            entry_price=avg_price,
            mark_price=mark_price,
            unrealized_profit=(mark_price - avg_price) * qty,
            liquidation_price=DECIMAL_ZERO,
            notional=mark_price * qty,
            initial_margin=avg_price * qty,
            maint_margin=DECIMAL_ZERO,
            margin_asset=QuoteCoin.USDT.value,
            update_time=self.strategy._get_current_time(),
        )

    def get_position_risk(self) -> List[PositionRisk]:
        """获取全部仓位风险列表"""
        return self._position_risk

    def get_position_summary(self) -> PositionStats:
        """聚合多空仓位，返回仓位汇总统计对象"""
        long_pos = self.get_position_risk_by_side(PositionSide.LONG)
        short_pos = self.get_position_risk_by_side(PositionSide.SHORT)
        long_qty = long_pos.position_amt if long_pos else DECIMAL_ZERO
        long_notional = long_pos.notional if long_pos else DECIMAL_ZERO
        long_upnl = long_pos.unrealized_profit if long_pos else DECIMAL_ZERO
        long_im = long_pos.initial_margin if long_pos else DECIMAL_ZERO
        long_mm = long_pos.maint_margin if long_pos else DECIMAL_ZERO

        short_qty = short_pos.position_amt if short_pos else DECIMAL_ZERO
        short_notional = short_pos.notional if short_pos else DECIMAL_ZERO
        short_upnl = short_pos.unrealized_profit if short_pos else DECIMAL_ZERO
        short_im = short_pos.initial_margin if short_pos else DECIMAL_ZERO
        short_mm = short_pos.maint_margin if short_pos else DECIMAL_ZERO

        net_qty = long_qty + short_qty
        total_notional = abs(long_notional) + abs(short_notional)
        net_notional = long_notional + short_notional
        total_upnl = long_upnl + short_upnl
        total_im = long_im + short_im
        total_mm = long_mm + short_mm

        is_hedged = long_qty > DECIMAL_ZERO and short_qty > DECIMAL_ZERO
        has_position = (long_qty > DECIMAL_ZERO) or (short_qty > DECIMAL_ZERO)

        return PositionStats(
            symbol=self.strategy.symbol,
            long_qty=long_qty,
            short_qty=short_qty,
            net_qty=net_qty,
            long_notional=long_notional,
            short_notional=short_notional,
            total_notional=total_notional,
            net_notional=net_notional,
            total_unrealized_profit=total_upnl,
            total_initial_margin=total_im,
            total_maint_margin=total_mm,
            is_hedged=is_hedged,
            has_position=has_position,
        )

    def get_current_margin(self) -> Decimal:
        """当前有效保证金 = 初始占用保证金 + 未实现盈亏"""
        stats = self.get_position_summary()
        return stats.total_initial_margin + stats.total_unrealized_profit

    def get_risk_rate(self) -> Decimal:
        """
        风险率 = 有效保证金 / 维持保证金
        风险率越低，爆仓风险越高
        """
        stats = self.get_position_summary()
        if stats.total_maint_margin == DECIMAL_ZERO:
            return GridConst.NO_POSITION_RISK_RATE

        current_margin = self.get_current_margin()
        self.strategy._logger_debug_dump(
            f"current_margin:{current_margin}, total_maint_margin:{stats.total_maint_margin}"
        )
        return current_margin / stats.total_maint_margin

    def get_profit_rate(self) -> Decimal:
        """持仓收益率 = 未实现盈亏 / 初始占用保证金"""
        stats = self.get_position_summary()
        if not stats.has_position or stats.total_initial_margin == DECIMAL_ZERO:
            return DECIMAL_ZERO

        return stats.total_unrealized_profit / stats.total_initial_margin

    def get_risk_level(self, loss_threshold_ratio: Decimal) -> RiskLevel:
        """
        判定风险等级：DANGER / WARNING / SAFE
        优先检查亏损阈值，再检查维持保证金风险率
        :param loss_threshold_ratio: 最大允许亏损比例阈值
        :现货不考虑风险
        """
        profit_rate = self.get_profit_rate()
        if profit_rate < -loss_threshold_ratio:
            self.logger.warning(
                f"⚠️ 账户亏损超限，profit_rate={profit_rate}, threshold=-{loss_threshold_ratio}"
            )
            return RiskLevel.DANGER

        risk_rate = self.get_risk_rate()
        danger_ratio = GridConst.DANGER_RATIO
        if risk_rate < danger_ratio:
            self.logger.warning(
                f"Risk rate too low, risk_rate={risk_rate}, danger_threshold={danger_ratio}"
            )
            return RiskLevel.DANGER

        warning_threshold = danger_ratio * 2
        if risk_rate < warning_threshold:
            self.logger.warning(
                f"Risk rate warning, risk_rate={risk_rate}, warning_threshold={warning_threshold}, loss_threshold={loss_threshold_ratio}"
            )
            return RiskLevel.WARNING

        return RiskLevel.SAFE