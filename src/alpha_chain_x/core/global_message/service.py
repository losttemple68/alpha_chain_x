# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Any, Optional

from alpha_chain_x.models.enums.consts import GlobalMessageReply, GlobalMessageRequest, GlobalMessageType
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.redis_rpc import RedisRpcClient, RedisRpcServer
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.strategy.manager.engine import get_strategy_engine


class GlobalMessageService:
    _instance: Optional["GlobalMessageService"] = None
    _init_lock = asyncio.Lock()

    def __init__(self):
        req_ch = RedisKeyPatterns.GLOBAL_CHANNEL["REQUEST"]
        rep_ch = RedisKeyPatterns.GLOBAL_CHANNEL["REPLY"]

        self._rpc_client: RedisRpcClient[GlobalMessageRequest, GlobalMessageReply] = RedisRpcClient(
            req_channel=req_ch,
            reply_channel=rep_ch
        )
        self._rpc_server: RedisRpcServer = RedisRpcServer(
            req_channel=req_ch,
            reply_channel=rep_ch
        )

        self._rpc_client._reply_model_parse = lambda raw: GlobalMessageReply(**raw)
        self._rpc_server._request_model_parse = lambda raw: GlobalMessageRequest(**raw)

    async def listen_global(self, target_id: str, stop_event: asyncio.Event):
        await self._rpc_server.listen(target_id, self._handle_message, stop_event=stop_event)

    async def _handle_message(self, target_id: str, req: GlobalMessageRequest) -> GlobalMessageReply:
        logger.debug(f"收到目标 {target_id} 全局消息: {req}")
        engine = await get_strategy_engine()

        try:
            res: Any
            if req.type == GlobalMessageType.STRATEGY_OPERATE:
                res = await engine.strategy_operate(target_id, req.data)
            elif req.type == GlobalMessageType.STRATEGY_RISK:
                res = await engine.get_strategy_risk_overview(target_id, req.data)
            elif req.type == GlobalMessageType.STRATEGY_POSITION:
                res = await engine.get_strategy_position_overview(target_id, req.data)
            elif req.type == GlobalMessageType.STRATEGY_DEBUG_SNAPSHOT:
                res = await engine.get_strategy_debug_snapshot(target_id)
            elif req.type == GlobalMessageType.STRATEGY_SET_DEBUG_PRINT_ENABLED:
                enable = req.data.get("enable", False)
                res = await engine.set_logger_debug_print(target_id, enable)
            else:
                raise Exception(f"未知消息类型: {req.type}")

            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=True,
                data=res
            )
        except Exception as e:
            logger.exception(f"RPC消息处理失败, target={target_id}, req_id={req.req_id}")
            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=False,
                error=str(e)
            )

    async def send_request(
        self,
        request: GlobalMessageRequest,
        timeout: float = 10
    ) -> Optional[GlobalMessageReply]:
        return await self._rpc_client.send_request(request, timeout=timeout)

    async def shutdown(self):
        """优雅关闭 client、server 两侧监听任务"""
        await self._rpc_client.shutdown()
        await self._rpc_server.shutdown()


async def get_global_message_service() -> GlobalMessageService:
    async with GlobalMessageService._init_lock:
        if GlobalMessageService._instance is None:
            GlobalMessageService._instance = GlobalMessageService()
    return GlobalMessageService._instance