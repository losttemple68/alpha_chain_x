# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import io
import os
import zipfile
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from dateutil.relativedelta import relativedelta
import pandas as pd
import aiohttp
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy import select, func
from alpha_chain_x.config.settings import settings
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.sql_models.kline_history import KlineHistory
from alpha_chain_x.models.enums.backtest_enum import KlineInterval, MarketDataType

DEFAULT_INIT_SYNC_YEAR = 1

class BaseDataDownloadService:
    """
    交易所历史数据下载 公共基类
    子类只需实现：生成下载URL、定义CSV列映射
    通用逻辑全部基类封装
    支持：K线, 资金费率, 逐笔成交 等多种数据类型
    """
    def __init__(self, db: AsyncSession):
        self.db: AsyncSession = db
        self.exchange: str = ""
        self.interval: str = KlineInterval.M1   # 默认1分钟K线
        logger.info(f"数据下载服务初始化: {self.exchange}, interval: {self.interval}")
        # 改为：当前文件同级的 data 目录
        current_dir = Path(__file__).parent
        self.data_root = current_dir / "data"
        self.data_root.mkdir(exist_ok=True)


    def _get_save_dir(self, symbol: str, data_type: MarketDataType) -> str:
        path = os.path.join(
            self.data_root,
            "market_data",
            self.exchange,
            symbol,
            data_type,
            self.interval
        )
        os.makedirs(path, exist_ok=True)
        return path


    async def get_latest_kline_time(self, symbol: str) -> Optional[datetime]:
        """
        查询库内该交易对、当前interval最新一根K线open_time
        返回 naive UTC datetime，无数据返回None
        """
        stmt = (
            select(func.max(KlineHistory.open_time))
            .where(
                KlineHistory.exchange == self.exchange,
                KlineHistory.symbol == symbol,
                KlineHistory.interval == self.interval
            )
        )
        res = await self.db.execute(stmt)
        max_ms_ts = res.scalar_one_or_none()
        if max_ms_ts is None:
            return None

        # 毫秒时间戳转UTC datetime
        sec_ts = max_ms_ts / 1000
        utc_dt = datetime.fromtimestamp(sec_ts, tz=timezone.utc)
        return utc_dt.replace(tzinfo=None)
    

    async def async_download_file(self, session: aiohttp.ClientSession, url: str, filepath: str) -> str:
        """通用异步下载，已存在则跳过"""
        if os.path.exists(filepath):
            logger.info(f"文件已存在，跳过下载: {filepath}")
            return filepath

        # proxy = "http://172.17.0.1:7897"
        # 模拟浏览器请求头，绕过校验
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Referer": "https://data.binance.vision/",
            "Accept": "*/*"
        }

        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=300),
                proxy=settings.PROXY_URL,
                headers=headers
            ) as resp:
                if resp.status == 404:
                    logger.warning(f"资源不存在跳过：{url}")
                    return filepath
                resp.raise_for_status()
                with open(filepath, "wb") as f:
                    async for chunk in resp.content.iter_chunked(1024 * 1024):
                        f.write(chunk)
            logger.info(f"✅ 下载完成: {os.path.basename(url)}")
            return filepath
        except Exception as e:
            logger.error(f"❌ 下载失败 {url}: {str(e)}")
            if os.path.exists(filepath):
                os.remove(filepath)
            raise


    async def parse_zip_to_df(self, zip_path: str, csv_cols: List[str]) -> pd.DataFrame:
        """通用解压 + 读取CSV"""
        with zipfile.ZipFile(zip_path, "r") as zf:
            csv_name = next((n for n in zf.namelist() if n.endswith(".csv")), None)
            if not csv_name:
                raise ValueError(f"ZIP 内无CSV文件: {zip_path}")

            with zf.open(csv_name) as fp:
                df = pd.read_csv(
                    io.TextIOWrapper(fp, "utf-8"),
                    names=csv_cols,
                    header=None
                )
                return df.dropna()


    async def bulk_insert_kline(self, symbol: str, df: pd.DataFrame):
        """通用K线批量入库 + 唯一索引去重"""
        rows = []
        for _, r in df.iterrows():
            # ✅ 先转为整数，避免字符串运算错误
            open_time_ms = int(r["open_time"])
            close_time_ms = int(r["close_time"])
            rows.append({
                "exchange": self.exchange,
                "symbol": symbol,
                "interval": self.interval,
                "open_time": open_time_ms,
                "open_datetime": datetime.fromtimestamp(open_time_ms / 1000),
                "close_time": close_time_ms,
                "close_datetime": datetime.fromtimestamp(close_time_ms / 1000),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": float(r["volume"]),
            })

        if not rows:
            logger.warning("无数据需要插入")
            return

        stmt = pg_insert(KlineHistory).values(rows)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["exchange", "symbol", "interval", "open_time"]
        )
        await self.db.execute(stmt)
        await self.db.commit()
        logger.info(f"✅ K线入库 {len(rows)} 条 | {self.exchange} {symbol}")


    def gen_urls(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        data_type: MarketDataType
    ) -> List[tuple[str, str]]:
        """子类必须重写：生成下载链接 (tag, url)"""
        raise NotImplementedError("子类必须实现 gen_urls 方法")


    async def process_single_file(
        self,
        zip_path: str,
        symbol: str,
        data_type: MarketDataType
    ):
        """子类必须重写：解析单个ZIP文件并入库"""
        raise NotImplementedError("子类必须实现 process_single_file 方法")


    async def download_kline_files(
        self,
        symbol: str,
        start: datetime,
        end: datetime
    ) -> Tuple[List[Tuple[str, str]], str]:
        """独立接口：仅下载K线文件，不解析｜已限制并发 2，增加进度日志（不刷屏）"""
        urls = self.gen_urls(symbol, start, end, MarketDataType.KLINE)
        logger.info(f"生成下载链接总数: {len(urls)} | {symbol}")
        save_dir = self._get_save_dir(symbol, MarketDataType.KLINE)
        total = len(urls)
        logger.info(f"📥 开始下载 {total} 个K线文件 | {self.exchange} {symbol} | 保存目录: {save_dir}")

        if total == 0:
            logger.warning("没有需要下载的K线文件，直接返回")
            return urls, save_dir

        # 🔥 限制并发：最多同时下载 2 个
        semaphore = asyncio.Semaphore(2)
        completed_count = 0  # 记录完成数量
        progress_log_interval = max(1, total // 5)  # 按总量 1/5 打印进度，避免刷屏

        async def limited_task(url_tag: str, coro):
            nonlocal completed_count
            async with semaphore:
                result = await coro
                completed_count += 1
                # 按间隔打印进度，减少日志刷屏
                if completed_count % progress_log_interval == 0 or completed_count == total:
                    progress_pct = round(completed_count / total * 100, 1)
                    logger.info(f"📥 下载进度: {completed_count}/{total} ({progress_pct}%) | 最新完成: {url_tag}")
                return result

        async with aiohttp.ClientSession() as session:
            tasks = []
            for day_tag, url in urls:
                filepath = os.path.join(save_dir, f"{day_tag}.zip")
                # ✅ 仅构造协程对象，不提前 await
                coro = self.async_download_file(session, url, filepath)
                tasks.append(limited_task(day_tag, coro))

            await asyncio.gather(*tasks)

        logger.info(f"✅ K线文件全部下载完成 | {self.exchange} {symbol} | 总数: {total}")
        return urls, save_dir


    async def parse_and_insert_kline(self, symbol: str, urls: List[tuple[str, str]], save_dir: str):
        """独立接口：仅解析并入库已下载的K线文件"""
        total = len(urls)
        logger.info(f"📊 开始解析入库 {total} 个K线文件 | {self.exchange} {symbol}")
        
        for idx, (day_tag, _) in enumerate(urls):
            zip_path = os.path.join(save_dir, f"{day_tag}.zip")
            if os.path.exists(zip_path):
                # 进度日志
                current = idx + 1
                progress = round(current / total * 100, 2)
                logger.info(f"🔍 处理第 {current}/{total} 个文件 | 进度 {progress}% | 文件：{os.path.basename(zip_path)}")
                
                await self.process_single_file(zip_path, symbol, MarketDataType.KLINE)
        
        logger.info(f"📊 K线文件解析入库全部完成 | {self.exchange} {symbol}")


    async def _sync_range(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        data_type: MarketDataType = MarketDataType.KLINE,
    ):
        """底层私有通用同步逻辑，统一处理下载+入库，不再对外暴露"""
        logger.info(f"🚀 底层同步执行 | {self.exchange} {symbol} | 区间 {start} ~ {end}")

        # 边界校验
        if start >= end:
            logger.info(f"ℹ️ 起始时间大于等于结束时间，无需同步 start={start} end={end}")
            return

        if data_type != MarketDataType.KLINE:
            raise ValueError(f"当前仅支持K线同步，不支持 {data_type.value}")

        urls, save_dir = await self.download_kline_files(symbol, start, end)
        await self.parse_and_insert_kline(symbol, urls, save_dir)

        logger.info(f"✅ 区间同步完成 | {self.exchange} {symbol}")


    async def init_sync_range_by_year(
        self,
        symbol: str,
        years: int = DEFAULT_INIT_SYNC_YEAR,
        data_type: MarketDataType = MarketDataType.KLINE,
    ):
        end = datetime.now(timezone.utc).replace(tzinfo=None)
        start = end - relativedelta(years=years)

        logger.info(
            f"📅 按年限全量同步 | {self.exchange} {symbol} | 往前{years}年，区间：{start} ~ {end}"
        )
        # 复用原有完整下载流程
        await self._sync_range(symbol=symbol, start=start, end=end, data_type=data_type)


    async def incr_sync_to_today(
        self,
        symbol: str,
        data_type: MarketDataType = MarketDataType.KLINE,
    ):
        """增量同步到今天"""
        end = datetime.now(timezone.utc).replace(tzinfo=None)
        latest_dt = await self.get_latest_kline_time(symbol)

        if latest_dt is None:
            await self.init_sync_range_by_year(symbol, years=DEFAULT_INIT_SYNC_YEAR, data_type=data_type)
            return
        
        start = latest_dt + relativedelta(minutes=1)
        logger.info(f"📈 【增量同步到今日】启动 {self.exchange} {symbol} | 上次数据：{latest_dt}，同步区间：{start} ~ {end}")
        await self._sync_range(symbol=symbol, start=start, end=end, data_type=data_type)
        logger.info(f"🎉 【增量同步到今日】全部完成 {self.exchange} {symbol}")