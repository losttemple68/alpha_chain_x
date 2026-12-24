# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Optional

from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.redis_stream import StreamRpcClient, StreamRpcServer
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.models.enums.consts import (
    ConnectorMessageType,
    GlobalMessageReply,
    GlobalMessageRequest,
)
from alpha_chain_x.models.pydantic_models.internal.exchange.order import WsMessageResponse
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import (
    PlaceOrderRequest,
    CancelOrderRequest,
    PositionRiskQuery,
    TradeClientConfig,
)
from alpha_chain_x.services.external.exchange.service.trade_service import TradeService
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class TradeProxyInstance:
    def __init__(self):
        self._trade_service = TradeService()

        trade_ch = RedisKeyPatterns.CONNECTOR_TRADE_CHANNEL

        self._up_req_ch = trade_ch["CONNECTOR_UP_REQ"]
        self._up_rep_ch = trade_ch["CONNECTOR_UP_REPLY"]
        self._down_req_ch = trade_ch["CONNECTOR_DOWN_REQ"]
        self._down_rep_ch = trade_ch["CONNECTOR_DOWN_REPLY"]

        # 上行事件上报客户端：TradeWorker → 主进程
        self._event_client = StreamRpcClient[GlobalMessageRequest, GlobalMessageReply](
            req_channel=self._up_req_ch,
            reply_channel=self._up_rep_ch,
        )
        self._event_client._parse_reply = self._parse_event_reply  # type: ignore[method-assign]

        # Worker 侧下行服务端：接收主进程下发指令
        self._downstream_server = StreamRpcServer(
            req_channel=self._down_req_ch,
            reply_channel=self._down_rep_ch,
            consumer_group="connector_trade_down_group",
            consumer_name="trade_worker_01",
        )
        self._downstream_server._parse_request = self._parse_downstream_request  # type: ignore[method-assign]
        self._downstream_server._build_reply = self._build_downstream_reply      # type: ignore[method-assign]

        self._listen_task: Optional[asyncio.Task] = None

    # ---------- 解析/构造注入 ----------
    @staticmethod
    def _parse_event_reply(raw: dict) -> GlobalMessageReply:
        return GlobalMessageReply.model_validate(raw)

    @staticmethod
    def _parse_downstream_request(raw: dict) -> GlobalMessageRequest:
        return GlobalMessageRequest.model_validate(raw)

    @staticmethod
    def _build_downstream_reply(
        req: GlobalMessageRequest,
        data: dict | None = None,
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

    # ---------- 生命周期 ----------
    async def start(self):
        # 事件客户端按需懒启动（send_request 内部会 ensure listener），
        # 这里显式预热一次，便于尽早暴露连接问题。
        try:
            await self._event_client._ensure_listener()
        except ConnectionError as e:
            logger.warning(f"TradeProxyInstance 事件客户端预热失败（可后续重试）: {e}")
        self._listen_task = asyncio.create_task(self._listen_loop(), name="trade_proxy_listen")
        logger.info("TradeProxyInstance(Stream) started, listening downstream commands")

    async def shutdown(self):
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
        await self._trade_service.disconnect_all()
        await self._event_client.shutdown()
        await self._downstream_server.shutdown()
        logger.info("TradeProxyInstance(Stream) shutdown done")

    # ---------- 下行消费循环 ----------
    async def _listen_loop(self):
        """持续接收主进程下发 CREATE_TRADE / CREATE_SUBSCRIPTION / PLACE_ORDER / CANCEL_ORDER 等"""
        try:
            async for req in self._downstream_server.subscribe_request():
                try:
                    reply = await self._handle_command(req)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.exception(f"TradeProxy handle command exception req_id={req.req_id}")
                    reply = GlobalMessageReply(
                        req_id=req.req_id,
                        target_id=req.target_id,
                        type=req.type,
                        success=False,
                        error=str(e),
                    )
                # 迭代消费模式需手动往回复流写入
                try:
                    redis = await get_redis_client()
                    await redis.xadd(
                        self._downstream_server._reply_key,
                        {"payload": reply.model_dump_json()},
                        maxlen=self._downstream_server.STREAM_TRIM_LEN,
                        approximate=True,
                    )
                except Exception as e:
                    logger.exception(
                        f"TradeProxy 回复写入失败 req_id={reply.req_id}（未ack，将走 xautoclaim 重投）: {e}"
                    )
        except asyncio.CancelledError:
            logger.info("TradeProxy listen loop cancelled")
            raise
        except Exception as e:
            logger.exception(f"TradeProxy listen loop fatal error: {e}")

    # ---------- 命令分发 ----------
    async def _handle_command(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        try:
            msg_type = ConnectorMessageType(req.type)
        except ValueError:
            return self._build_downstream_reply(
                req, success=False, error=f"unknown command type: {req.type}"
            )

        match msg_type:
            case ConnectorMessageType.CREATE_TRADE:
                return await self._handle_create_trade(req)
            case ConnectorMessageType.PLACE_ORDER:
                return await self._handle_place_order(req)
            case ConnectorMessageType.CANCEL_ORDER:
                return await self._handle_cancel_order(req)
            case ConnectorMessageType.GET_POSITION_RISK:
                return await self._handle_get_position_risk(req)
            case _:
                return self._build_downstream_reply(
                    req, success=False, error=f"unsupported command type: {req.type}"
                )

    # ---------- 具体命令 ----------
    async def _handle_create_trade(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        logger.debug(f"handle create trade: {req}")
        if not req.data:
            return self._build_downstream_reply(req, success=False, error="empty config")
        try:
            trade_conf = TradeClientConfig.from_dict(req.data)
        except Exception as e:
            return self._build_downstream_reply(
                req, success=False, error=f"TradeClientConfig validate fail: {e}"
            )

        strategy_id = trade_conf.strategy_id
        if not strategy_id:
            return self._build_downstream_reply(
                req, success=False, error="strategy_id is empty in TradeClientConfig"
            )

        async def _cb_for_strategy(data: WsMessageResponse) -> bool:
            return await self._on_trade_callback(strategy_id, data)

        ok = await self._trade_service.create_trade(trade_conf, callback=_cb_for_strategy)
        result = self._build_downstream_reply(req, success=ok)
        logger.debug(f"handle create trade result: {result}")
        return result

    async def _handle_place_order(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        try:
            order_req = PlaceOrderRequest.from_dict(req.data)
        except Exception as e:
            return self._build_downstream_reply(
                req, success=False, error=f"PlaceOrderRequest validate fail: {e}"
            )
        order_id = await self._trade_service.place_order(order_req)
        return self._build_downstream_reply(
            req, success=order_id is not None, data={"order_id": order_id}
        )

    async def _handle_cancel_order(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        try:
            cancel_req = CancelOrderRequest.from_dict(req.data)
        except Exception as e:
            return self._build_downstream_reply(
                req, success=False, error=f"CancelOrderRequest validate fail: {e}"
            )
        ok = await self._trade_service.cancel_order(
            api_key=cancel_req.api_key,
            symbol=cancel_req.symbol,
            order_id=cancel_req.order_id,
            strategy_id=cancel_req.strategy_id,
            product_type=cancel_req.product_type,
            new_client_order_id=cancel_req.new_client_order_id
        )
        return self._build_downstream_reply(req, success=ok)

    async def _handle_get_position_risk(self, req: GlobalMessageRequest) -> GlobalMessageReply:
        try:
            query = PositionRiskQuery.from_dict(req.data)
            resp = await self._trade_service.get_position_risk(query)
            return self._build_downstream_reply(req, success=True, data=resp)
        except Exception as e:
            logger.exception(f"fail req_id={req.req_id}")
            return self._build_downstream_reply(req, success=False, error=str(e))

    # ---------- 上行回调 ----------
    async def _on_trade_callback(self, strategy_id: str, trade_data: WsMessageResponse) -> bool:
        """交易所订单/成交 WS 推送 → 封装 TRADE_EVENT 上报主进程"""
        logger.debug(f"trade_data: {trade_data}, type:{type(trade_data)}")
        try:
            req = GlobalMessageRequest(
                type=ConnectorMessageType.TRADE_EVENT.value,
                target_id=strategy_id,
                data=trade_data.model_dump(),
            )
            resp = await self._event_client.send_request(req)
            success = bool(resp and resp.success)
            if not success:
                logger.warning(f"trade上报失败 strategy_id={trade_data.strategy_id}")
            return success
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception(f"_on_trade_callback error: {e}")
            return False