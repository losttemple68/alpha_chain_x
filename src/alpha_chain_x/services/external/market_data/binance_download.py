# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import aiohttp
import pandas as pd
from datetime import datetime
from typing import List
from dateutil.relativedelta import relativedelta
from alpha_chain_x.models.enums.exchange_enum import Exchange
from .base_data_download import BaseDataDownloadService
from alpha_chain_x.models.enums.backtest_enum import MarketDataType
from alpha_chain_x.infrastructure.logging.logger_factory import logger

# 币安U本位 1m K线 CSV固定列
BINANCE_KLINE_COLS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_asset_volume", "number_of_trades",
    "taker_buy_base", "taker_buy_quote", "ignore"
]

# 资金费率列（扩展示例）
BINANCE_FUNDING_COLS = ["time", "funding_rate", "funding_time"]


class BinanceKlineDownloadService(BaseDataDownloadService):
    def __init__(self, db):
        super().__init__(db)
        self.exchange = Exchange.BINANCE
        self.base_host = "https://data.binance.vision/data/futures/um"


    def gen_urls(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        data_type: MarketDataType
    ) -> List[tuple[str, str]]:
        """
        智能 URL 生成（时区安全 + 整月按月，不足月按天）
        - 完整月份：使用 monthly 整月 zip
        - 末尾不完整月份：使用 daily 逐日 zip
        - 开头非完整月：也做逐日处理（正确边界）
        """
        urls = []
        # 去除时区信息，转为 naive datetime
        current = start.replace(tzinfo=None)
        end_naive = end.replace(tzinfo=None)
        data_path = "klines"

        logger.info(f"start naive: {current}, end naive: {end_naive}")

        while True:
            # 当前月第一天
            month_start = datetime(year=current.year, month=current.month, day=1)
            # 下个月第一天
            next_month_start = month_start + relativedelta(months=1)
            # 当月最后一天
            month_end = next_month_start - relativedelta(days=1)

            # 情况1：整个月份都在查询区间内 → 使用整月下载
            if month_end <= end_naive:
                year_month = month_start.strftime("%Y-%m")
                filename = f"{symbol}-{self.interval}-{year_month}.zip"
                url = f"{self.base_host}/monthly/{data_path}/{symbol}/{self.interval}/{filename}"
                urls.append((year_month, url))
                # 跳到下月继续循环
                current = next_month_start
                continue

            # 情况2：剩余部分是不完整月份 → 逐天下载
            day = current
            while day <= end_naive:
                day_tag = day.strftime("%Y-%m-%d")
                filename = f"{symbol}-{self.interval}-{day_tag}.zip"
                url = f"{self.base_host}/daily/{data_path}/{symbol}/{self.interval}/{filename}"
                urls.append((day_tag, url))
                day += relativedelta(days=1)
            break

        logger.info(f"生成待下载文件总数: {urls} | {symbol} {self.interval}")
        return urls


    async def process_single_file(self, zip_path: str, symbol: str, data_type: MarketDataType):
        if data_type == MarketDataType.KLINE:
            await self._process_kline(zip_path, symbol)
        else:
            raise NotImplementedError("不支持的数据类型")

    async def _process_kline(self, zip_path: str, symbol: str):
        """处理 K线 入库"""
        df = await self.parse_zip_to_df(zip_path, BINANCE_KLINE_COLS)
        df = df[["open_time", "open", "high", "low", "close", "volume", "close_time"]].copy()

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna()

        if df.empty:
            return

        # 分批入库，永不报错
        BATCH = 500
        total = len(df)
        for i in range(0, total, BATCH):
            batch = df.iloc[i:i+BATCH]
            await self.bulk_insert_kline(symbol, batch)
            logger.info(f"✅ 入库 {i+len(batch)}/{total} | {symbol}")


    # ------------------------------
    # 统一下载入口（根据 data_type）
    # ------------------------------
    async def download_data_files(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        data_type: MarketDataType
    ) -> tuple[List[tuple[str, str]], str]:
        urls = self.gen_urls(symbol, start, end, data_type)
        save_dir = self._get_save_dir(symbol, data_type)

        async with aiohttp.ClientSession() as session:
            tasks = []
            for tag, url in urls:
                ext = "zip"
                filepath = f"{save_dir}/{tag}.{ext}"
                tasks.append(self.async_download_file(session, url, filepath))
            await asyncio.gather(*tasks)

        logger.info(f"📥 下载完成: {data_type.value} {symbol}")
        return urls, save_dir