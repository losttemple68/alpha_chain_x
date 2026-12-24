# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import Enum


class WsMessageType(str, Enum):
    """系统级消息类型"""
    ERROR       = "error"
    PING        = "ping"
    PONG        = "pong"
    HEARTBEAT   = "heartbeat"
    CONNECT     = "connect"
    DISCONNECT  = "disconnect"


    # 业务逻辑-------------------------------------------