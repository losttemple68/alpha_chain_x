# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
from typing import Optional
from datetime import datetime
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.routing import APIRouter
from .ws_server import WebSocketServer
from .message_handler import WebSocketMessageHandler
from alpha_chain_x.infrastructure.websocket.models import WebSocketMessage
from alpha_chain_x.infrastructure.websocket.protocol import WsMessageType
from alpha_chain_x.infrastructure.logging.logger_factory import logger

DEFAULT_PREFIX = "/ws"


class WebSocketDispatch:
    """WebSocket路由器管理器"""

    def __init__(self, prefix: str = DEFAULT_PREFIX):
        self.router = APIRouter()
        self.prefix = prefix.rstrip("/")
        self.server = WebSocketServer()
        self.handler = WebSocketMessageHandler(self.server)

        print(f"WebSocket服务器启动, 路由前缀: {self.prefix}")
        # 注册路由
        self._register_routes()

    def _register_routes(self) -> None:
        """注册WebSocket路由"""
        @self.router.websocket(f"{self.prefix}")
        async def websocket_main(websocket: WebSocket, token: Optional[str] = None):
            client_id = None
            try:
                await websocket.accept()
                logger.info("WebSocket 连接已接受")
            except Exception as e:
                logger.error(f"接受连接失败: {e}")
                await websocket.close(code=1008)
                return

            try:
                # 建立连接
                client_id = await self._establish_connection(websocket, token)

                # 消息处理循环
                while True:
                    # 接收消息
                    raw_message = await websocket.receive_text()

                    # 处理消息
                    await self._process_message(client_id, raw_message, websocket)
            except WebSocketDisconnect:
                await self._handle_disconnect(client_id, "客户端断开连接")
            except Exception as e:
                logger.exception(f"WebSocket连接异常: {str(e)}")
                await self._handle_disconnect(client_id, f"连接异常: {str(e)}")

    async def _establish_connection(self, websocket: WebSocket, token: Optional[str]) -> str:
        # 注册连接到服务器
        client_id = await self.server.handle_connection(websocket, token)

        logger.info(f"客户端连接成功: {client_id}, token:{token}")
        return client_id

    async def _process_message(
        self,
        client_id: str,
        raw_message: str,
        websocket: WebSocket
    ) -> None:
        try:
            # 解析消息
            message_data = json.loads(raw_message)
            message = WebSocketMessage(**message_data)

            # 验证消息类型
            if not message.type:
                await self._send_error(websocket, "消息类型缺失")
                return

            # 处理消息
            await self.handler.handle_message(client_id, message)

        except json.JSONDecodeError as e:
            logger.error(f"消息JSON解析失败: {client_id}, 错误: {e}")
            await self._send_error(websocket, "消息格式错误, 必须是有效的JSON")
        except Exception as e:
            logger.exception(f"消息处理失败: {client_id}, 错误: {e}")
            await self._send_error(websocket, f"处理消息失败: {str(e)}")

    async def _send_error(self, websocket: WebSocket, error_message: str) -> None:
        try:
            error_msg = WebSocketMessage(
                type=WsMessageType.ERROR,
                metadata={
                    "message": error_message,
                    "timestamp": datetime.now().isoformat()
                }
            )
            await websocket.send_json(error_msg.model_dump())
        except Exception as e:
            logger.error(f"发送错误消息失败: {e}")

    async def _handle_disconnect(self, client_id: Optional[str], reason: str) -> None:
        if client_id:
            await self.server.handle_disconnection(client_id, reason)
            logger.info(f"连接断开: {client_id}, 原因: {reason}")


_ws_dispatch_instance: Optional["WebSocketDispatch"] = None


def get_ws_dispatch() -> "WebSocketDispatch":
    """获取 WebSocketDispatch 单例"""
    global _ws_dispatch_instance
    if _ws_dispatch_instance is None:
        _ws_dispatch_instance = WebSocketDispatch()
    return _ws_dispatch_instance
