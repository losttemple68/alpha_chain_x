# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import IntEnum, StrEnum


class BinanceStreamUrl(StrEnum):
    # REST 接口
    BASE_UF_REST_URL = "https://fapi.binance.com"   # U本位
    BASE_SPOT_REST_URL = "https://api.binance.com"  # 现货REST

    # WebSocket 统一地址（市场 + 用户数据流 共用）
    
    BASE_WS_URL = "wss://ws-fapi.binance.com"
    # ====================== WebSocket 三类数据流完整地址 ======================
    # 高频公共行情 Public
    WS_PUBLIC_STREAM = "wss://fstream.binance.com/public"
    # 常规行情 Market
    WS_MARKET_STREAM = "wss://fstream.binance.com/market"
    # 私有用户数据流 Private（订单/持仓/账户更新，需listenKey）
    WS_PRIVATE_STREAM = "wss://fstream.binance.com/private"
    # ====================== 现货（WebSocket API 订阅方案，替代 listenKey） ======================
    WS_SPOT_STREAM = "wss://stream.binance.com:9443"
    # 现货用户数据流必须走 WS API，不再有 listenKey
    WS_SPOT_API = "wss://ws-api.binance.com:443/ws-api/v3"

    # U本位 listenKey 接口路径（仅 U本位使用）
    PATH_FUTURES_LISTEN_KEY = "/fapi/v1/listenKey"


class BinanceEventType(StrEnum):
    """币安WebSocket事件类型枚举"""
    ACCOUNT_UPDATE = "ACCOUNT_UPDATE"           
    ORDER_TRADE_UPDATE = "ORDER_TRADE_UPDATE"    # 订单交易更新
    LISTEN_KEY_EXPIRED = "listenKeyExpired"
    FUNDING_FEE = "FUNDING_FEE"

    # 现货
    EXECUTION_REPORT = "executionReport"
    OUTBOUND_ACCOUNT_POSITION = "outboundAccountPosition"
    EVENT_STREAM_TERMINATED = "eventStreamTerminated"


class BinanceAPIMethod(StrEnum):
    """交易所 WebSocket 接口方法枚举"""
    ORDER_PLACE = "order.place"
    ORDER_CANCEL = "order.cancel"

    # 持仓相关
    ACCOUNT_POSITION = "v2/account.position" 


class BinanceStreamType(StrEnum):
    """币安合约WS数据流名称枚举"""
    CONTINUOUS_KLINE_1M = "continuousKline_1m"
    MARKET_PRICE = "markPrice"
    TICKER = "ticker"


class BinanceContractType(StrEnum):
    """连续合约contractType参数枚举"""
    PERPETUAL = "perpetual"       # 永续


class BinanceWsStatus(IntEnum):
    """币安合约WS接口返回status状态码"""
    SUCCESS = 200

    @classmethod
    def is_success(cls, code: int) -> bool:
        return code == cls.SUCCESS.value