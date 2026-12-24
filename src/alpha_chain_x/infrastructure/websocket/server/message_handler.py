# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Dict
from datetime import datetime
from collections.abc import Callable
from .ws_server import WebSocketServer
from alpha_chain_x.infrastructure.websocket.protocol import WsMessageType
from alpha_chain_x.infrastructure.websocket.models import ClientInfo, WebSocketMessage
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class WebSocketMessageHandler:
    """WebSocket消息处理器"""

    def __init__(self, server: WebSocketServer):
        self.server = server
        self._handlers: Dict[str, Callable] = {
            WsMessageType.PING: self._handle_ping,
        }

    async def handle_message(
        self,
        client_id: str,
        message: WebSocketMessage
    ) -> None:
        """处理收到的消息"""
        try:
            # 验证消息类型
            if not message.type:
                await self._send_error(client_id, "消息类型缺失")
                return

            # 获取处理器
            handler = self._handlers.get(message.type)
            if handler:
                await handler(client_id, message)
            else:
                await self._send_error(client_id, f"未知消息类型: {message.type}")

        except Exception as e:
            logger.error(f"处理消息失败: {e}")
            await self._send_error(client_id, f"处理失败: {str(e)}")

    async def _handle_ping(self, client_info: ClientInfo, message: WebSocketMessage) -> None:
        """处理心跳消息"""
        # 更新活动时间
        await self.server._update_client_activity(client_info.client_id)

        # 回复pong
        pong_message = WebSocketMessage(
            metadata={"timestamp": datetime.now().timestamp()},
        )
        await self.server.send_to_client(client_info.client_id, pong_message)

    async def _send_error(self, client_id: str, error_message: str) -> None:
        """发送错误消息"""
        error_msg = WebSocketMessage(
            type=WsMessageType.ERROR,
            metadata={
                "message": error_message,
                "timestamp": datetime.now().isoformat()
            }
        )
        await self.server.send_to_client(client_id, error_msg)