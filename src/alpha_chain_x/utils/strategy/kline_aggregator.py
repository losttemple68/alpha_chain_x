# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import List, Optional
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class KLineAggregator:
    """
    1min K线 聚合为 H1 / H4
    - H1：每60根完整1minK线聚合，按小时时间窗对齐
    - H4：每240根完整1minK线聚合，按4小时时间窗对齐
    - D1：每1440根完整1minK线聚合，按日线时间窗对齐
    - 仅聚合数量达标的完整标准时间窗口，不足根数直接丢弃
    - 要求输入 1min K线 按 open_time 升序排列、为标准1分钟K线
    """

    # 毫秒时间戳配置：(窗口跨度毫秒, 完整K线根数)
    _INTERVAL_CFG = {
        KlineInterval.H1: (3600 * 1000, 60),
        KlineInterval.H4: (4 * 3600 * 1000, 240),
    }

    @staticmethod
    def aggregate(
        klines_1m: List[Kline],
        target_interval: KlineInterval = KlineInterval.H4
    ) -> List[Kline]:
        if not klines_1m or target_interval not in KLineAggregator._INTERVAL_CFG:
            logger.warning(
                f"[聚合-{target_interval.value}] 参数无效：m1数量={len(klines_1m)}, 目标周期={target_interval}"
            )
            return []

        span_ms, full_bar_num = KLineAggregator._INTERVAL_CFG[target_interval]

        # ========== 【日志1：入口基础信息，确认输入参数与数据范围】 ==========
        first_ts = klines_1m[0].open_time
        last_ts = klines_1m[-1].open_time
        logger.info(
            f"[聚合-{target_interval.value}] 开始聚合 | "
            f"M1总数: {len(klines_1m)} | "
            f"时间范围: {first_ts} ~ {last_ts} | "
            f"窗口跨度: {span_ms}ms | 满窗根数: {full_bar_num}"
        )

        aggregated: List[Kline] = []

        # 状态变量 - 显式类型注解
        cur_count: int = 0
        window_start: int = 0
        window_end: int = 0
        cur_open: Decimal
        cur_high: Decimal
        cur_low: Decimal
        cur_close: Decimal
        cur_vol: Decimal = Decimal(0)
        cur_open_time: int = 0
        cur_close_time: Optional[int]

        invalid_kline_count: int = 0
        # ========== 新增统计变量 ==========
        incomplete_window_count: int = 0  # 不完整被丢弃的窗口数
        jump_window_count: int = 0        # 跳空的窗口数

        for kline in klines_1m:
            open_time = kline.open_time
            if open_time is None:
                invalid_kline_count += 1
                continue

            if cur_count == 0:
                # 初始化新窗口
                window_start = (open_time // span_ms) * span_ms
                window_end = window_start + span_ms
                cur_open = kline.open
                cur_high = kline.high
                cur_low = kline.low
                cur_close = kline.close
                cur_vol = kline.volume
                cur_open_time = open_time
                cur_close_time = kline.close_time
                cur_count = 1
                continue

            # 同窗口内更新
            if open_time < window_end:
                cur_high = max(cur_high, kline.high)
                cur_low = min(cur_low, kline.low)
                cur_close = kline.close
                cur_vol += kline.volume
                cur_close_time = kline.close_time
                cur_count += 1
            else:
                # ========== 【日志2：窗口闭合时检查是否完整，不完整则告警】 ==========
                if cur_count >= full_bar_num:
                    aggregated.append(Kline(
                        open_time=cur_open_time,
                        close_time=cur_close_time,
                        open=cur_open,
                        high=cur_high,
                        low=cur_low,
                        close=cur_close,
                        volume=cur_vol
                    ))
                else:
                    incomplete_window_count += 1
                    logger.warning(
                        f"[聚合-{target_interval.value}] 不完整窗口被丢弃 | "
                        f"窗口区间: {window_start} ~ {window_end} | "
                        f"实际根数: {cur_count}/{full_bar_num} | "
                        f"缺失: {full_bar_num - cur_count} 根M1"
                    )

                # ========== 【日志3：检查是否跳窗（中间缺了多个完整窗口）】 ==========
                new_window_start = (open_time // span_ms) * span_ms
                if new_window_start > window_end:
                    jump_num = (new_window_start - window_end) // span_ms
                    jump_window_count += jump_num
                    logger.warning(
                        f"[聚合-{target_interval.value}] 时间断档跳窗 | "
                        f"上一窗口结束: {window_end} | 新窗口开始: {new_window_start} | "
                        f"中间跳过 {jump_num} 个完整窗口"
                    )

                # 初始化下一个窗口
                window_start = new_window_start
                window_end = window_start + span_ms
                cur_open = kline.open
                cur_high = kline.high
                cur_low = kline.low
                cur_close = kline.close
                cur_vol = kline.volume
                cur_open_time = open_time
                cur_close_time = kline.close_time
                cur_count = 1

        # 处理最后剩余窗口
        if cur_count >= full_bar_num:
            aggregated.append(Kline(
                open_time=cur_open_time,
                close_time=cur_close_time,
                open=cur_open,
                high=cur_high,
                low=cur_low,
                close=cur_close,
                volume=cur_vol
            ))
        else:
            incomplete_window_count += 1
            logger.warning(
                f"[聚合-{target_interval.value}] 末尾不完整窗口被丢弃 | "
                f"窗口区间: {window_start} ~ {window_end} | "
                f"实际根数: {cur_count}/{full_bar_num}"
            )

        if invalid_kline_count > 0:
            logger.warning(f"[聚合-{target_interval.value}] 跳过无open_time的无效M1: {invalid_kline_count} 根")

        # ========== 【日志4：聚合结果汇总】 ==========
        if aggregated:
            logger.info(
                f"[聚合-{target_interval.value}] 聚合完成 | "
                f"成功生成: {len(aggregated)} 根 | "
                f"丢弃不完整窗口: {incomplete_window_count} 个 | "
                f"时间断档跳窗: {jump_window_count} 个 | "
                f"结果时间范围: {aggregated[0].open_time} ~ {aggregated[-1].open_time}"
            )
        else:
            logger.warning(f"[聚合-{target_interval.value}] 聚合完成，未生成任何有效K线")

        return aggregated
