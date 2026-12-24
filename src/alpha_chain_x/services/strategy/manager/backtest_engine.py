# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from decimal import Decimal
from typing import Optional, Type, Callable, Awaitable, cast

from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus, StrategyType
from alpha_chain_x.core.strategy.backtest.base_backtest import BaseBacktestStrategy
from alpha_chain_x.core.strategy.backtest.backtest_metrics import BacktestMetrics
from alpha_chain_x.models.pydantic_models.internal.exchange.market import KlineData
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestParams, EquityCurve
from alpha_chain_x.repository.account.user_api_keys_repo import UserApiKeysRepo
from alpha_chain_x.repository.backtest.job_repo import BacktestJobRepo
from alpha_chain_x.services.common.kline_query_service import get_kline_from_db
from alpha_chain_x.services.strategy.backtest.grid_backtest import FuturesGridStrategyBacktest, SpotGridStrategyBacktest
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestReport
from alpha_chain_x.models.sql_models.backtest_result_record import BacktestRecord, BacktestRecordSchema
from alpha_chain_x.infrastructure.logging.logger_factory import bt_logger
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from sqlalchemy.ext.asyncio import AsyncSession


class BacktestEngine:
    """回测引擎"""
    def __init__(self):
        # 运行时状态
        self.strategy: Optional[BaseBacktestStrategy] = None
        self.is_running: bool = False
        self.progress_callback: Optional[Callable[[float], Awaitable[None]]] = None

    def set_progress_callback(self, callback: Optional[Callable[[float], Awaitable[None]]]):
        self.progress_callback = callback

    async def run(self, params: BacktestParams) -> BacktestReport:
        try:
            async with get_async_session() as session:
                # 1. 创建策略
                await self._create_strategy(params, session)
                # 2. 初始化
                await self._initialize_strategy()
                # 3. 获取K线数据
                kline_data = await self._get_kline_data(params, session)
                if not kline_data:
                    raise ValueError("K线数据为空")
                # 4. 执行逐K线回测
                bt_logger.info(f"执行K线回测start_ts:{params.start_ts}, end_ts:{params.end_ts}, kline_start:{kline_data.start_ts}, kline_end:{kline_data.end_ts}")
                await self._run_bars(kline_data)
                # 5. 生成并返回报告
                report = self.generate_report() 
                self._print_backtest_report(report)
                return report
        except Exception as e:
            bt_logger.exception(f"回测失败: {str(e)}")
        finally:
            # 确保状态重置
            self.is_running = False
            if self.strategy:
                status_stopping = cast(StrategyInstanceStatus, StrategyInstanceStatus.STOPPING)
                await self.strategy.set_status(status_stopping)
                status_stop = cast(StrategyInstanceStatus, StrategyInstanceStatus.STOPPED)
                await self.strategy.set_status(status_stop)

    async def _create_strategy(self, params: BacktestParams, session: AsyncSession):
        strategy_cls = self.get_backtest_strategy_cls(params)

        api_info = await UserApiKeysRepo.get_raw_by_api_id(params.api_id, params.user_id, session)
        dto = UserApiKeyDTO.model_validate(api_info.to_dict())

        self.strategy = strategy_cls(params, dto)

    @staticmethod
    def get_backtest_strategy_cls(params: BacktestParams) -> Type[BaseBacktestStrategy]:
        if params.code == StrategyType.GRID.code:
            if params.product_type == ProductType.SPOT:
                return SpotGridStrategyBacktest
            elif params.product_type == ProductType.USDT_FUTURES:
                return FuturesGridStrategyBacktest

        raise ValueError(f"不支持的策略组合: code={params.code}, product_type={params.product_type}")

    async def _initialize_strategy(self):
        """初始化策略"""
        try:
            if not self.strategy:
                raise RuntimeError("策略未创建")
            await self.strategy.initialize()
            target_status = cast(StrategyInstanceStatus, StrategyInstanceStatus.RUNNING)
            await self.strategy.set_status(target_status)
            self.is_running = True
        except Exception as e:
            bt_logger.exception(f"策略初始化失败: {str(e)}")
            raise e

    async def _run_bars(self, kline_data: KlineData):
        """逐K线驱动回测"""
        # 并发大数据量的情况下，一次性取kline, 可能OOM，后续改造
        strategy = self.strategy
        if not strategy:
            raise RuntimeError("策略未创建")

        factor_service = strategy.factor_service
        await factor_service.load_indicator_cache(start_ts=kline_data.start_ts, end_ts=kline_data.end_ts)

        bars = kline_data.data
        total_bars = len(bars)
        first_10_bars = bars[:10]
        for idx, bar in enumerate(first_10_bars):
            bt_logger.info(f"bar[{idx}] open_time={bar.open_time}, open={bar.open}, close={bar.close}")

        bt_logger.info(f"回测开始, 共 {total_bars} 条K线")
        MAX_BACKTEST_BARS = 500000   # 测试用
        for idx in range(total_bars):
            if idx > MAX_BACKTEST_BARS:
                break

            bar = bars[idx]
            strategy.current_price = bar.close
            strategy.current_timestamp = bar.open_time

            strategy.logger.debug(f"idx:{idx}, price: {bar.close}==================================================")
            await factor_service.log_all_indicators()

            # 撮合
            await strategy.match_pending_orders()
            # 策略逻辑
            await strategy.on_bar()
            # 记录净值
            await strategy.record_equity_snapshot()

            if self.progress_callback:
                percent = round((idx + 1) / total_bars * 100, 2)
                try:
                    callback_result = self.progress_callback(percent)
                    if asyncio.iscoroutine(callback_result):
                        await callback_result
                except Exception as e:
                    bt_logger.warning(f"进度上报失败: {str(e)}")

        # 回测完成保存净值曲线
        await strategy.save_equity_curve_to_db()
        await BacktestJobRepo.update_status(
            task_id=strategy.task_id,
            user_id=strategy.user_id,
            job_status=BacktestStatus.SUCCESS,
        )

    def generate_report(self) -> BacktestReport:
        """生成回测报告"""
        if not self.strategy:
            raise RuntimeError("策略未运行")

        return BacktestMetrics.generate_report(equity_curve=self.strategy.equity_curve)

    async def get_report(self, task_id: str) -> BacktestReport:
        # 从数据库查询回测记录
        backtest_record = await async_find_by_fields(
            BacktestRecord,
            task_id=task_id,
            to_model=BacktestRecordSchema
        )
        if not backtest_record:
            raise ValueError(f"回测任务不存在: {task_id}")
        # 数据库 JSON 还原 EquityCurve
        equity_curve = EquityCurve(**backtest_record.equity_curve)
        report = BacktestMetrics.generate_report(equity_curve)
        return report

    async def _get_kline_data(self, params: BacktestParams, session: AsyncSession) -> Optional[KlineData]:
        bars = await get_kline_from_db(
            session=session,
            exchange=params.exchange,
            symbol=params.symbol,
            interval=params.interval,
            start_time=params.start_ts,
            end_time=params.end_ts,
        )
        if not bars:
            bt_logger.warning(f"获取K线数据失败: {params.symbol}")
        return bars

    def _print_backtest_report(self, report: BacktestReport):
        """打印完整回测报告（含多空盈亏、手续费、资金费）"""
        if not self.strategy:
            return

        logger = self.strategy.logger

        def _fmt(v):
            if v is None:
                return "0.00"
            if isinstance(v, Decimal):
                return f"{v:.2f}"
            return str(v)

        logger.info("=" * 70)
        logger.info("📊 回测结果报告")
        logger.info("=" * 70)
        logger.info(f"回测时间:      {report.start_time} ~ {report.end_time}")

        # 收益概览
        logger.info(f"总收益率:      {_fmt(report.total_return_pct)}%")
        logger.info(f"年化收益率:    {_fmt(report.annual_return_pct)}%")
        logger.info(f"日均收益率:    {_fmt(report.daily_return_pct)}%")
        logger.info(f"初始权益:      {_fmt(report.initial_equity)} U")
        logger.info(f"最终权益:      {_fmt(report.final_equity)} U")
        logger.info("-" * 50)

        # 多空盈亏
        logger.info(f"【多仓】已实现盈亏:  {_fmt(report.long_realized_pnl)} U")
        logger.info(f"【空仓】已实现盈亏:  {_fmt(report.short_realized_pnl)} U")
        logger.info(f"总已实现盈亏:       {_fmt(report.total_realized_pnl)} U")
        logger.info("-" * 50)
        logger.info(f"【多仓】未实现盈亏:  {_fmt(report.long_unrealized_pnl)} U")
        logger.info(f"【空仓】未实现盈亏:  {_fmt(report.short_unrealized_pnl)} U")
        logger.info(f"总未实现盈亏:       {_fmt(report.total_unrealized_pnl)} U")
        logger.info("-" * 50)

        # 交易成本
        logger.info(f"总手续费:          {_fmt(report.total_fee)} U")
        logger.info(f"总资金费:          {_fmt(report.total_funding_fee)} U")
        logger.info("-" * 50)

        # 风险指标
        logger.info(f"最大回撤:          {_fmt(report.max_drawdown_pct)}%")
        logger.info(f"最大回撤恢复:      {_fmt(report.max_drawdown_recovery_days)} 天")
        logger.info(f"年化波动率:        {_fmt(report.annual_volatility_pct)}%")
        logger.info(f"最大连续亏损:      {_fmt(report.max_consecutive_loss)} 次")
        logger.info("-" * 50)

        # 风险调整收益
        logger.info(f"夏普比率:          {_fmt(report.sharpe_ratio)}")
        logger.info(f"卡玛比率:          {_fmt(report.calmar_ratio)}")
        logger.info(f"收益回撤比:        {_fmt(report.return_drawdown_ratio)}")
        logger.info("-" * 50)

        # 交易统计
        logger.info(f"胜率:              {_fmt(report.win_rate_pct)}%")
        logger.info(f"盈亏比:            {_fmt(report.profit_factor)}")
        logger.info(f"总交易次数:        {_fmt(report.trade_count)} 次")
        logger.info("=" * 70)
