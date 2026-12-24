# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
import asyncio
import json
import redis.asyncio as redis
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Final
from alpha_chain_x.infrastructure.logging.logger_factory import market_logger
from alpha_chain_x.infrastructure.websocket.client.ws_client import WebSocketClient
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.binance_enum import BinanceStreamUrl, BinanceStreamType
from alpha_chain_x.models.enums.common import CacheTTL, RedisDB
from alpha_chain_x.models.enums.exchange_enum import Exchange, SubscribeType, Symbol, ProductType
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline, MarketTicker
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from .base_market_subscriber import BaseMarketSubscriber

# 1.底层socket已经实现重连了
# 2.底层socket已经实现ping/pong
# ==================== 常量定义====================
SUBSCRIBE_METHOD: Final[str] = "SUBSCRIBE"
SUBSCRIBE_ID: Final[int] = 1
NO_DATA_WARNING_INTERVAL: Final[timedelta] = timedelta(minutes=1)        # ticker 阈值
KLINE_NO_DATA_WARNING_INTERVAL: Final[timedelta] = timedelta(minutes=3)  # kline 阈值
WS_CONNECT_TIMEOUT: Final[int] = 10
MARKET_INFO_CACHE_EXPIRE_TIME = 30            # 市场信息缓存时长
KLINE_CACHE_EXPIRE_TIME = 120                 # K线缓存稍长一点
MAX_KLINE_RETAIN_COUNT = 60                   # K线缓存数量限制
RAW_LOG_INTERVAL_MS: Final[int] = 60_000

WATCHDOG_POLL_INTERVAL: Final[int] = 10       # watchdog 轮询间隔（秒）
RECONNECT_BACKOFF_BASE: Final[int] = 20       # 重连失败退避基数（秒）
RECONNECT_BACKOFF_MAX: Final[int] = 120       # 重连失败退避上限（秒）

# 币安连续合约K线固定配置
CONTINUOUS_KLINE_STREAM_FORMAT: Final[str] = "{symbol}_perpetual@continuousKline_1m"

class BinanceMarketSubscriber(BaseMarketSubscriber):
    """币安行情数据订阅类（优化版，低日志版）
    功能: 订阅币安合约WebSocket行情, 解析并缓存至Redis
    """
    def __init__(self, product_type: ProductType, symbols: List[str]):
        self._last_update_ts: Dict[str, int] = {}
        self.THROTTLE_MS = 1000  # 1000ms 限流
        # 核心配置
        self.product_type: ProductType = product_type
        self.symbols: List[str] = sorted(symbols)
        self.symbols_key: str = "_".join(self.symbols)

        # WebSocket 地址配置
        if self.product_type == ProductType.USDT_FUTURES:
            self.base_url:str = BinanceStreamUrl.WS_MARKET_STREAM
        elif self.product_type == ProductType.SPOT:
            self.base_url:str = BinanceStreamUrl.WS_SPOT_STREAM
        else:
            raise ValueError(f"不支持的产品类型: {product_type}")

        # 连接实例
        self.client: Optional[WebSocketClient] = None
        self.ws_uri: Optional[str] = None
        self.subscribe_type: Optional[SubscribeType] = None

        # 状态管理
        self._last_market_ts: datetime = datetime.now()          # ticker 流最后数据时间（watchdog 依据）
        self._last_kline_ts: datetime = datetime.now()           # kline 流最后数据时间（仅观测）
        self._last_raw_log_ts: int = 0
        self._raw_ticker_buffer: Dict[str, dict] = {}

        self.is_running: bool = False
        self.is_closing: bool = False
        self._redis_client: Optional[redis.Redis] = None
        self._watchdog_task: Optional[asyncio.Task] = None
        self._build_stream_cb = None  # 保存构建流回调，给watchdog重连使用

    @property
    def inst_ids(self) -> List[str]:
        return self.symbols

    async def _start_subscription(self, subscribe_type: SubscribeType, build_stream_func) -> bool:
        if self.is_running:
            market_logger.error(
                f"实例已在运行 {self.subscribe_type}，禁止切换为 {subscribe_type}，必须新建实例"
            )
            return False

        self.is_running = True
        self.is_closing = False
        self.subscribe_type = subscribe_type
        self._build_stream_cb = build_stream_func
        if subscribe_type == SubscribeType.TICKER:
            self._watchdog_task = asyncio.create_task(self._watchdog_ticker())
        elif subscribe_type == SubscribeType.KLINE:
            self._watchdog_task = asyncio.create_task(self._watchdog_kline())

        try:
            await self._initialize(build_stream_func)
            market_logger.info(f"✅ {self.subscribe_type} 订阅成功 | {self.symbols}")
            return True
        except Exception as e:
            market_logger.exception(f"{self.subscribe_type} 订阅启动失败: {e}")
            return False

    async def _initialize(self, build_streams_callback) -> None:
        if self.client:
            await self.client.close()

        await self._get_redis()
        streams = build_streams_callback()
        self.ws_uri = self._get_ws_url(streams)

        self.client = WebSocketClient(uri=self.ws_uri, timeout=WS_CONNECT_TIMEOUT)
        self.client.register_callback(self._route_message)
        ok = await self.client.connect()
        if not ok:
            raise RuntimeError(f"WebSocket connect failed: {self.ws_uri}")

        now = datetime.now()
        self._last_market_ts = now
        self._last_kline_ts = now
        self._last_raw_log_ts = 0
        self._last_update_ts.clear()

        market_logger.info(f"WebSocket连接成功: {self.ws_uri}")

    async def subscribe_market_data(self) -> bool:
        """启动行情订阅：合约markPrice，现货trade"""
        def build_stream():
            if self.product_type == ProductType.USDT_FUTURES:
                return [f"{sym.lower()}@markPrice" for sym in self.inst_ids]
            elif self.product_type == ProductType.SPOT:
                return [f"{sym.lower()}@aggTrade" for sym in self.inst_ids]
            else:
                raise ValueError(f"不支持 {self.product_type}")

        return await self._start_subscription(
            subscribe_type=SubscribeType.TICKER,
            build_stream_func=build_stream,
        )

    async def subscribe_kline_data(self) -> bool:
        """启动连续合约 1m K线订阅"""
        if self.product_type == ProductType.SPOT:
            market_logger.error("SPOT现货不支持 continuousKline 连续K线订阅")
            return False

        def build_kline_streams():
            return [
                CONTINUOUS_KLINE_STREAM_FORMAT.format(symbol=sym.lower())
                for sym in self.symbols
            ]
        return await self._start_subscription(
            subscribe_type=SubscribeType.KLINE,
            build_stream_func=build_kline_streams
        )

    async def _route_message(self, message: Dict):
        try:
            if not message or not isinstance(message, dict):
                return

            stream = message.get("stream", "")
            if not stream:
                return

            now = datetime.now()
            if BinanceStreamType.CONTINUOUS_KLINE_1M.value in stream:
                self._last_kline_ts = now
                await self._handle_kline_message(message)
            else:
                self._last_market_ts = now
                await self._handle_market_message(message)
        except Exception as e:
            market_logger.exception(f"消息路由异常: {e}")

    async def _handle_market_message(self, message: Dict) -> None:
        try:
            data = message.get("data")
            if not data:
                market_logger.warning(f"market消息data为空: {message}")
                return

            ticker = self._fill_market_ticker(data)
            if not ticker:
                market_logger.warning(f"_fill_market_ticker 返回None，丢弃本条行情 data={data}")
                return

            self._log_ticker_batch(ticker)
            now_ms = int(datetime.now().timestamp() * 1000)
            last_ts = self._last_update_ts.get(ticker.symbol, 0)
            if now_ms - last_ts < self.THROTTLE_MS:
                return

            self._last_update_ts[ticker.symbol] = now_ms
            asyncio.create_task(self._save_ticker_to_redis(ticker))
        except Exception as e:
            market_logger.exception(f"处理行情异常: {e}")

    def _log_ticker_batch(self, ticker: MarketTicker) -> None:
        """缓存解析好的ticker，间隔到了批量打印，每个symbol只保留最新一条"""
        ticker_dict = ticker.model_dump(mode="json")
        self._raw_ticker_buffer[ticker.symbol] = ticker_dict

        now_ms = int(datetime.now().timestamp() * 1000)
        if now_ms - self._last_raw_log_ts < RAW_LOG_INTERVAL_MS:
            return

        snapshot = self._raw_ticker_buffer.copy()
        self._raw_ticker_buffer.clear()
        self._last_raw_log_ts = now_ms
        raw_str = json.dumps(snapshot, ensure_ascii=False)
        market_logger.info(f"[TICKER-BATCH]{self.product_type} {raw_str}")

    def _fill_market_ticker(self, data: Dict) -> Optional[MarketTicker]:
        symbol = data.get("s")
        if not symbol:
            market_logger.warning(f"Ticker原始数据s字段为空 data={data}")
            return None

        try:
            return MarketTicker(
                symbol=symbol,
                last_price=Decimal(str(data.get("p", "0"))),
                base_coin=Symbol(symbol).base(),
                timestamp=data.get("E", 0)
            )
        except Exception as e:
            market_logger.error(f"Ticker解析异常 {symbol}: {e}, raw={data}")
            return None

    async def _handle_kline_message(self, message: Dict):
        try:
            raw_data= message.get("data", {})
            symbol = str(raw_data.get("ps"))
            data = raw_data.get("k", {})
            if not data:
                return

            is_closed = data.get("x", False)
            if not is_closed:
                return

            kline = Kline(
                open_time=data.get("t", 0),
                open=Decimal(str(data.get("o", "0"))),
                high=Decimal(str(data.get("h", "0"))),
                low=Decimal(str(data.get("l", "0"))),
                close=Decimal(str(data.get("c", "0"))),
                volume=Decimal(str(data.get("v", "0"))),
                close_time=data.get("T", None),
            )

            asyncio.create_task(self._save_kline_to_redis(symbol, kline))
        except Exception as e:
            market_logger.exception(f"K线解析异常: {e}")

    async def _save_ticker_to_redis(self, data: MarketTicker):
        try:
            redis_key = RedisKeyPatterns.QUOTE_DATA.format(
                exchange=Exchange.BINANCE.value,
                product_type=self.product_type.value,
                symbol=data.symbol
            )
            redis_client = await self._get_redis()
            if not redis_client:
                market_logger.error(f"获取Redis客户端失败")
                return

            await redis_client.set(
                redis_key,
                data.model_dump_json(),
                ex=MARKET_INFO_CACHE_EXPIRE_TIME,
            )
        except Exception:
            market_logger.exception("Ticker写入Redis异常")

    async def _save_kline_to_redis(self, symbol: str, kline: Kline):
        try:
            redis_key = RedisKeyPatterns.KLINE_DATA.format(
                exchange=Exchange.BINANCE.value,
                product_type=self.product_type.value,
                symbol=symbol,
                interval=KlineInterval.M1.value
            )
            redis_client = await self._get_redis()
            if not redis_client:
                market_logger.error(f"获取Redis客户端失败")
                return

            await redis_client.lpush(redis_key, kline.model_dump_json())
            await redis_client.ltrim(redis_key, 0, MAX_KLINE_RETAIN_COUNT - 1)
            await redis_client.expire(redis_key, CacheTTL.ONE_WEEK.value)
        except Exception as e:
            market_logger.error(f"K线存入Redis失败 {symbol}: {e}")

    def _get_ws_url(self, streams: List[str]) -> str:
        stream_path = "/".join(streams)
        return f"{self.base_url}/stream?streams={stream_path}"

    async def _get_redis(self) -> Optional[redis.Redis]:
        if self._redis_client:
            return self._redis_client
        try:
            self._redis_client = await get_redis_client(RedisDB.MARKET)
            return self._redis_client
        except Exception:
            return None

    async def _watchdog_ticker(self):
        """ticker 流静默监控：阈值 1 分钟"""
        await self._watchdog_loop(
            get_last_ts=lambda: self._last_market_ts,
            threshold=NO_DATA_WARNING_INTERVAL,
            stream_name="ticker",
        )

    async def _watchdog_kline(self):
        """kline 流静默监控：阈值 3 分钟（1m K线正常 60s 一次）"""
        await self._watchdog_loop(
            get_last_ts=lambda: self._last_kline_ts,
            threshold=KLINE_NO_DATA_WARNING_INTERVAL,
            stream_name="kline",
        )

    async def _watchdog_loop(self, get_last_ts, threshold: timedelta, stream_name: str):
        """通用 watchdog 循环：检测静默 → 重连 → 失败退避"""
        reconnect_failures = 0
        while self.is_running and not self.is_closing:
            await asyncio.sleep(WATCHDOG_POLL_INTERVAL)

            now = datetime.now()
            last_ts = get_last_ts()
            delta = now - last_ts
            if delta <= threshold:
                continue

            market_logger.warning(
                f"⚠️ {stream_name} 流长时间未收到数据，准备主动重连WS | "
                f"last_ts={last_ts.isoformat()}, 静默时长={delta}"
            )

            if self.client:
                await self.client.close()

            try:
                await self._initialize(build_streams_callback=self._build_stream_cb)
                market_logger.info(f"✅ {stream_name} watchdog WS重建成功")
                reconnect_failures = 0
            except Exception as e:
                reconnect_failures += 1
                backoff = min(RECONNECT_BACKOFF_BASE * reconnect_failures, RECONNECT_BACKOFF_MAX)
                market_logger.exception(
                    f"{stream_name} watchdog 行情WS自动重连失败 "
                    f"(第{reconnect_failures}次，{backoff}s后重试): {e}"
                )
                await asyncio.sleep(backoff)

    async def get_subscription_info(self) -> Dict:
        return {
            "exchange": Exchange.BINANCE,
            "symbols": self.symbols,
            "subscribe_type": self.subscribe_type,
            "ws_uri": self.ws_uri,
            "is_connected": self.client is not None and self.client.is_connected,
            "last_market_ts": self._last_market_ts.isoformat(),
            "last_kline_ts": self._last_kline_ts.isoformat(),
        }

    async def close(self) -> None:
        market_logger.info(f"行情订阅已开始关闭: {self.symbols}")
        self.is_running = False
        self.is_closing = True

        if self._watchdog_task and not self._watchdog_task.done():
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass

        if self.client:
            await self.client.close()

        market_logger.info(f"✅ 行情订阅已关闭: {self.symbols}")
