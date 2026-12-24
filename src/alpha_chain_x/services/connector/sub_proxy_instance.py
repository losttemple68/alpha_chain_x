# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Optional

from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_stream import StreamRpcClient, StreamRpcServer
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import CreateSubscriptionConfig
from alpha_chain_x.services.external.exchange.service.user_subscription_service import UserSubscriptionService
from alpha_chain_x.models.enums.consts import (
    ConnectorMessageType,
    GlobalMessageRequest,
    GlobalMessageReply,
)
from alpha_chain_x.models.pydantic_models.internal.exchange.order import UserEvent
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class SubProxyInstance:
    def __init__(self, event_req_ch: str, event_rep_ch: str, req_ch: str, rep_ch: str):
        self._sub_service = UserSubscriptionService()

        self._event_client = StreamRpcClient[GlobalMessageRequest, GlobalMessageReply](
            req_channel=event_req_ch,
            reply_channel=event_rep_ch,
        )
        self._event_client._parse_reply = self._parse_event_reply  # type: ignore[method-assign]

        self._downstream_server = StreamRpcServer(
            req_channel=req_ch,
            reply_channel=rep_ch,
            consumer_group="connector_sub_down_group",
            consumer_name="sub_worker",
        )
        self._downstream_server._parse_request = self._parse_downstream_request  # type: ignore[method-assign]
        self._downstream_server._build_reply = self._build_downstream_reply  # type: ignore[method-assign]

        self._listen_task: Optional[asyncio.Task] = None

    @staticmethod
    def _parse_event_reply(raw: dict) -> GlobalMessageReply:
        return GlobalMessageReply.model_validate(raw)

    @staticmethod
    def _parse_downstream_request(raw: dict) -> GlobalMessageRequest:
        return GlobalMessageRequest.model_validate(raw)

    @staticmethod
    def _build_downstream_reply(
        req: GlobalMessageRequest,
        data=None,
        success: bool = True,
        error: Optional[str] = None,
    ) -> GlobalMessageReply:
        return GlobalMessageReply(
            req_id=req.req_id,
            target_id=req.target_id,
            type=req.type,
            success=success,
            data=data if success else None,
            error=error,
        )

    async def start(self):
        try:
            await self._event_client._ensure_listener()
        except ConnectionError as e:
            logger.warning(f"SubProxyInstance 事件客户端预热失败（可后续重试）: {e}")
        self._listen_task = asyncio.create_task(self._listen_loop(), name="sub_proxy_listen")
        logger.info(
            f"SubProxyInstance(Stream) started, consumer={self._downstream_server._consumer}"
        )

    async def shutdown(self):
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
        await self._sub_service.shutdown()
        await self._event_client.shutdown()
        await self._downstream_server.shutdown()
        logger.info("SubProxyInstance(Stream) shutdown done")

    async def _listen_loop(self):
        try:
            async for req in self._downstream_server.subscribe_request():
                try:
                    reply = await self._handle_command(req)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.exception(f"SubProxy handle command exception req_id={req.req_id}")
                    reply = GlobalMessageReply(
                        req_id=req.req_id,
                        target_id=req.target_id,
                        type=req.type,
                        success=False,
                        error=str(e),
                    )

                redis = await get_redis_client()
                await redis.xadd(
                    self._downstream_server._reply_key,
                    {"payload": reply.model_dump_json()},
                    maxlen=self._downstream_server.STREAM_TRIM_LEN,
                    approximate=True,
                )
        except asyncio.CancelledError:
            logger.info("SubProxy listen loop cancelled")
            raise
        except Exception as e:
            logger.exception(f"SubProxy listen loop fatal error: {e}")
            raise

    async def _handle_command(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        logger.info(f"[SubProxy] 收到主进程命令: type={req.type}, target={req.target_id}")
        try:
            msg_type = ConnectorMessageType(req.type)
        except ValueError:
            return self._build_downstream_reply(
                req, success=False, error=f"unknown command type: {req.type}"
            )

        if msg_type == ConnectorMessageType.CREATE_SUBSCRIPTION:
            return await self._handle_create_subscription(req)
        return self._build_downstream_reply(
            req, success=False, error="unknown sub command"
        )

    async def _handle_create_subscription(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        if not req.data:
            return self._build_downstream_reply(req, success=False, error="empty config")
        try:
            sub_cfg = CreateSubscriptionConfig.from_dict(req.data)
        except Exception as e:
            return self._build_downstream_reply(
                req, success=False, error=f"CreateSubscriptionConfig validate fail: {e}"
            )
        strategy_id = sub_cfg.strategy_id
        if not strategy_id:
            return self._build_downstream_reply(
                req, success=False, error="strategy_id is empty in CreateSubscriptionConfig"
            )
        async def _cb_for_strategy(data) -> bool:
            return await self._on_sub_callback(strategy_id, data)
        
        ok = await self._sub_service.create_subscription(
            sub_cfg, callback=_cb_for_strategy
        )
        return self._build_downstream_reply(req, success=ok)

    async def _on_sub_callback(self, strategy_id: str, account_data: UserEvent) -> bool:
        try:
            req = GlobalMessageRequest(
                type=ConnectorMessageType.ACCOUNT_EVENT.value,
                target_id=strategy_id,
                data=account_data.model_dump(),
            )
            resp = await self._event_client.send_request(req)
            success = bool(resp and resp.success)
            if not success:
                logger.warning(f"sub上报失败 account_data={account_data}")

            return success
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception(f"_on_sub_callback error: {e}")
            return False