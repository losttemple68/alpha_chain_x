# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import uuid
import asyncio
from datetime import datetime
from typing import Optional
from fastapi import WebSocket
from .conn_manager import ConnectionManager
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.infrastructure.websocket.models import WebSocketMessage
from alpha_chain_x.infrastructure.websocket.protocol import WsMessageType


class WebSocketServer:
    def __init__(self, manager: Optional[ConnectionManager] = None):
        self.manager = manager or ConnectionManager()
        self._lock = asyncio.Lock()
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._running = True

    async def start_heartbeat(self, interval_seconds: int = 30):
        """启动心跳检查任务"""
        if self._heartbeat_task is None:
            self._heartbeat_task = asyncio.create_task(
                self._heartbeat_loop(interval_seconds)
            )
            logger.info(f"心跳检查已启动，间隔: {interval_seconds}秒")

    async def shutdown(self):
        """关闭WebSocket服务器"""
        self._running = False

        # 取消心跳任务
        if self._heartbeat_task and not self._heartbeat_task.done():
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
            logger.info("心跳检查已停止")

        # 关闭所有连接
        async with self._lock:
            client_ids = self.manager.get_all_client_ids()
            for client_id in client_ids:
                try:
                    websocket = self.manager.get_websocket(client_id)
                    if websocket:
                        await websocket.close(code=1001, reason="服务关闭")
                except Exception:
                    pass
                finally:
                    await self.manager.disconnect(client_id)

        logger.info("WebSocket服务器已关闭")

    async def _heartbeat_loop(self, interval_seconds: int):
        """心跳检查循环"""
        while self._running:
            try:
                await asyncio.sleep(interval_seconds)
                if self._running:
                    timeout_count = await self.heartbeat_check(interval_seconds)
                    if timeout_count > 0:
                        logger.info(f"心跳检查断开 {timeout_count} 个连接")
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.exception(f"心跳检查异常: {e}")
                await asyncio.sleep(5)  # 异常后等待5秒重试

    async def handle_connection(self, websocket: WebSocket, token: Optional[str] = None) -> str:
        """接受WebSocket连接"""
        async with self._lock:
            client_id = "unknown"
            try:
                client_id = self._generate_client_id()
                client_info = await self.manager.connect(
                    websocket,
                    client_id,
                    token
                )

                welcome_message = WebSocketMessage(
                    type=WsMessageType.CONNECT,
                    metadata={
                        "message": "连接成功",
                        "client_id": client_info.client_id,
                        "timestamp": datetime.now().isoformat()
                    }
                )
                await websocket.send_text(welcome_message.model_dump_json())

                return client_info.client_id

            except Exception as e:
                logger.exception(f"连接失败 {client_id}: {str(e)}")
                raise

    async def handle_disconnection(self, client_id: str, reason: str = "正常断开"):
        """处理连接断开"""
        async with self._lock:
            try:
                # 先尝试正常关闭
                websocket = self.manager.get_websocket(client_id)
                if websocket:
                    try:
                        await websocket.close(code=1000, reason=reason)
                    except Exception:
                        pass

                # 从管理器移除
                await self.manager.disconnect(client_id)

            except Exception as e:
                logger.exception(f"处理断开连接失败: {str(e)}")

    async def send_to_client(
        self,
        client_id: str,
        message: WebSocketMessage,
        retry: int = 3
    ) -> bool:
        """发送消息到指定客户端"""
        websocket = self.manager.get_websocket(client_id)
        if not websocket:
            logger.info(f"客户端不存在: {client_id}")
            return False

        for attempt in range(retry):
            try:
                await websocket.send_text(message.model_dump_json())
                await self._update_client_activity(client_id)
                return True

            except Exception as e:
                if attempt < retry - 1:
                    logger.warning(f"发送消息失败，重试中: {client_id}, 错误: {e}")
                    await asyncio.sleep(0.1)
                else:
                    logger.error(f"发送消息失败: {client_id}, 错误: {e}")
                    return False

        return False

    async def broadcast(
        self,
        message: WebSocketMessage,
        exclude_client_id: Optional[str] = None
    ) -> int:
        """广播到所有连接"""
        async with self._lock:  # 🔒 加锁
            client_ids = self.manager.get_all_client_ids().copy()  # 复制一份

        # 发送时不加锁，避免阻塞
        sent_count = 0
        tasks = []

        for client_id in client_ids:
            if client_id == exclude_client_id:
                continue

            # 异步发送
            task = asyncio.create_task(
                self.send_to_client(client_id, message)
            )
            tasks.append((client_id, task))

        # 等待所有发送完成
        for client_id, task in tasks:
            try:
                if await task:
                    sent_count += 1
            except Exception as e:
                logger.error(f"广播到 {client_id} 失败: {e}")

        return sent_count

    async def _send_json(self, websocket: WebSocket, message: WebSocketMessage):
        """发送JSON消息"""
        try:
            await websocket.send_json(message.model_dump())
        except (RuntimeError, ConnectionResetError) as e:
            logger.warning(f"发送消息时连接已关闭: {e}")
            raise

    async def _update_client_activity(self, client_id: str):
        """更新客户端活动时间"""
        client_info = self.manager.get_client_info(client_id)
        if client_info:
            client_info.last_activity = datetime.now()

    def _generate_client_id(self) -> str:
        return str(uuid.uuid4())

    async def heartbeat_check(self, timeout_seconds: int = 30) -> int:
        """心跳检查 - 避免锁内 IO"""
        # 1. 快速获取需要断开的客户端列表
        timeout_clients = []
        current_time = datetime.now()

        async with self._lock:
            client_ids = list(self.manager._client_info.keys())

            for client_id in client_ids:
                client_info = self.manager._client_info.get(client_id)
                if not client_info:
                    continue

                inactive_seconds = (current_time - client_info.last_activity).total_seconds()
                if inactive_seconds > timeout_seconds:
                    # 先标记，不立即删除
                    timeout_clients.append(client_id)

        # 2. 不在锁内执行网络 IO
        for client_id in timeout_clients:
            logger.info(f"心跳超时: {client_id}")
            # 这个函数内部会获取锁
            await self.handle_disconnection(client_id, "心跳超时")

        return len(timeout_clients)
