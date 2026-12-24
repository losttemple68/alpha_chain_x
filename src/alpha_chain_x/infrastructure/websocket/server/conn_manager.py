# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Dict, Optional, List, Tuple
from datetime import datetime
from fastapi import WebSocket

from alpha_chain_x.infrastructure.websocket.models import ClientInfo
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.auth.jwt.jwt_manager import jwt_manager


class ConnectionManager:
    """WebSocket连接管理器"""

    def __init__(self):
        self._lock = asyncio.Lock()
        self._connections: Dict[str, WebSocket] = {}  # client_id -> websocket
        self._client_info: Dict[str, ClientInfo] = {}  # client_id -> ClientInfo

    # ========== 连接管理 ==========
    async def connect(
        self,
        websocket: WebSocket,
        client_id: str,
        token: Optional[str] = None
    ) -> ClientInfo:
        """建立新的WebSocket连接"""
        async with self._lock:
            self._connections[client_id] = websocket

            user_id = None
            if token:
                user_id = jwt_manager.get_user_id(token)

            # 创建客户端信息
            client_info = ClientInfo(
                client_id=client_id,
                user_id=user_id,
                token=token,
                ip_address=self._get_client_real_ip(websocket),
                user_agent=self._get_client_user_agent(websocket),
                connected_at=datetime.now(),
                last_activity=datetime.now()
            )
            self._client_info[client_id] = client_info

            logger.info(f"客户端连接成功: {client_id}, 用户: {user_id}")

            return client_info

    async def disconnect(self, client_id: str) -> Tuple[bool, Optional[int]]:
        """断开连接"""
        async with self._lock:
            if client_id not in self._connections:
                return False, None

            # 获取用户ID
            client_info = self._client_info.get(client_id)
            user_id = client_info.user_id if client_info else None

            # 移除连接
            self._connections.pop(client_id, None)
            self._client_info.pop(client_id, None)

            logger.info(f"连接断开: {client_id}, 用户: {user_id}")
            return True, user_id

    # ========== 查询方法 ==========
    def get_websocket(self, client_id: str) -> Optional[WebSocket]:
        """获取WebSocket连接对象"""
        return self._connections.get(client_id)

    def get_client_info(self, client_id: str) -> Optional[ClientInfo]:
        """获取客户端信息"""
        return self._client_info.get(client_id)

    def get_all_client_ids(self) -> List[str]:
        """获取所有客户端ID"""
        return list(self._connections.keys())

    # ========== 状态检查 ==========
    def is_client_connected(self, client_id: str) -> bool:
        """检查客户端是否已连接"""
        return client_id in self._connections

    # ========== 属性访问 ==========
    @property
    def connection_count(self) -> int:
        """当前连接数"""
        return len(self._connections)

    # ========== 工具方法 ==========
    def _get_client_real_ip(self, websocket: WebSocket) -> Optional[str]:
        """获取客户端真实IP地址"""
        try:
            # 从headers中获取
            headers = getattr(websocket, "headers", {})

            # 1. 检查X-Real-IP
            real_ip = headers.get("x-real-ip")
            if real_ip:
                return real_ip.strip()

            # 2. 检查X-Forwarded-For
            if "x-forwarded-for" in headers:
                xff = headers.get("x-forwarded-for")
                if xff:
                    return xff.split(",")[0].strip()

            # 3. 从scope获取
            if hasattr(websocket, "scope"):
                client = websocket.scope.get("client")
                if client and isinstance(client, tuple) and len(client) > 0:
                    return str(client[0])

        except Exception as e:
            logger.error(f"获取客户端IP失败: {str(e)}")

        return None

    def _get_client_user_agent(self, websocket: WebSocket) -> Optional[str]:
        """获取客户端User-Agent"""
        try:
            headers = getattr(websocket, "headers", {})

            # 尝试不同的大小写
            for key in ["user-agent", "User-Agent", "USER-AGENT"]:
                if key in headers:
                    ua = headers.get(key)
                    if ua:
                        return ua.strip()

        except Exception:
            pass

        return None
