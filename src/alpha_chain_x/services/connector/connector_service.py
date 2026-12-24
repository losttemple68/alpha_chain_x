# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Callable, List, Optional, Dict, Any
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.redis_stream import StreamRpcClient, StreamRpcServer
from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.enums.consts import GlobalMessageRequest, GlobalMessageReply, ConnectorMessageType
from alpha_chain_x.models.pydantic_models.internal.exchange.order import UserEvent, WsMessageResponse
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import CancelOrderRequest, CreateSubscriptionConfig, PlaceOrderRequest, PositionRiskQuery, TradeClientConfig
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO


class ConnectorService:
    """【主进程侧入口服务】sub、trade独立通道，Stream版本"""
    def __init__(self, api_info: UserApiKeyDTO, strategy_id: str, logger: UvicLogger):
        self.logger = logger
        sub_ch = RedisKeyPatterns.CONNECTOR_SUB_CHANNEL
        trade_ch = RedisKeyPatterns.CONNECTOR_TRADE_CHANNEL

        # ========== Sub 下行：主进程 → SubWorker 下发订阅命令 ==========
        self._sub_forward_client = StreamRpcClient[GlobalMessageRequest, GlobalMessageReply](
            req_channel=sub_ch["CONNECTOR_DOWN_REQ"],
            reply_channel=sub_ch["CONNECTOR_DOWN_REPLY"]
        )
        # Sub 上行：SubWorker → 主进程上报账户事件
        self._sub_event_server = StreamRpcServer(
            req_channel=sub_ch["CONNECTOR_UP_REQ"],
            reply_channel=sub_ch["CONNECTOR_UP_REPLY"],
            consumer_group=f"connector_sub_up_group:{strategy_id}",
            consumer_name=f"connector_sub_up_main:{strategy_id}",
        )

        # ========== Trade 下行：主进程 → TradeWorker 下发交易命令 ==========
        self._trade_forward_client = StreamRpcClient[GlobalMessageRequest, GlobalMessageReply](
            req_channel=trade_ch["CONNECTOR_DOWN_REQ"],
            reply_channel=trade_ch["CONNECTOR_DOWN_REPLY"]
        )
        # Trade 上行：TradeWorker → 主进程上报交易事件
        self._trade_event_server = StreamRpcServer(
            req_channel=trade_ch["CONNECTOR_UP_REQ"],
            reply_channel=trade_ch["CONNECTOR_UP_REPLY"],
            consumer_group=f"connector_trade_up_group:{strategy_id}",
            consumer_name=f"connector_trade_up_main:{strategy_id}",
        )

        self._sub_server_task: Optional[asyncio.Task] = None
        self._trade_server_task: Optional[asyncio.Task] = None

        self._api_info = api_info
        self._strategy_id = strategy_id
        self._trade_callback: Optional[Callable] = None
        self._sub_callback: Optional[Callable] = None

        def parse_req(raw: dict) -> GlobalMessageRequest:
            return GlobalMessageRequest.model_validate(raw)

        # Client侧解析reply：现在解析 GlobalMessageReply
        def parse_reply(raw: dict) -> GlobalMessageReply:
            return GlobalMessageReply.model_validate(raw)

        self._sub_event_server._request_model_parse = parse_req
        self._trade_event_server._request_model_parse = parse_req
        self._sub_forward_client._reply_model_parse = parse_reply
        self._trade_forward_client._reply_model_parse = parse_reply

    def register_trade_callback(self, callback: Callable) -> None:
        if self._trade_callback:
            raise Exception("trade 回调已注册")
        self._trade_callback = callback

    def register_sub_callback(self, callback: Callable) -> None:
        if self._sub_callback:
            raise Exception("sub 回调已注册")
        self._sub_callback = callback

    async def start(self):
        self.logger.info("ConnectorService Stream 双链路RPC启动中...")
        await self._sub_forward_client._ensure_listener()
        await self._trade_forward_client._ensure_listener()

        # 上行server 监听，target_id 区分
        self._sub_server_task = asyncio.create_task(
            self._sub_event_server.listen(
                target_id=self._strategy_id,
                handler=self.handle_sub_event,
            ),
            name=f"connector_sub_up_listen:{self._strategy_id}",
        )
        self._trade_server_task = asyncio.create_task(
            self._trade_event_server.listen(
                target_id=self._strategy_id,
                handler=self.handle_trade_event,
            ),
            name=f"connector_trade_up_listen:{self._strategy_id}",
        )
        self.logger.info("ConnectorService Stream 双链路RPC启动完成")

    async def shutdown(self):
        if self._sub_server_task:
            self._sub_server_task.cancel()
            try:
                await self._sub_server_task
            except asyncio.CancelledError:
                pass
        if self._trade_server_task:
            self._trade_server_task.cancel()
            try:
                await self._trade_server_task
            except asyncio.CancelledError:
                pass

        await self._sub_forward_client.shutdown()
        await self._trade_forward_client.shutdown()

    async def on_create_subscription(self, config: CreateSubscriptionConfig) -> bool:
        self.logger.info(f"on_create_subscription-----------: {config}")
        api_key = config.api_key
        product_type_str = config.product_type.value
        target_id = f"{api_key}:{product_type_str}"
        request = GlobalMessageRequest(
            type=ConnectorMessageType.CREATE_SUBSCRIPTION.value,
            target_id=target_id,
            data=config.to_dict(),
        )
        response = await self._sub_forward_client.send_request(request)
        self.logger.info(f"下发创建订阅 target_id={target_id}, config={config}")
        if response is None:
            self.logger.error("on_create_subscription: 转发客户端返回 response 为空")
            return False

        self.logger.info(f"on_create_subscription: {response}")
        return response.success

    async def on_create_trade(self, config: TradeClientConfig) -> bool:
        self.logger.info(f"on_create_trade---------------: {config}")
        strategy_id = config.strategy_id
        request = GlobalMessageRequest(
            type=ConnectorMessageType.CREATE_TRADE.value,
            target_id=strategy_id,
            data=config.to_dict()
        )
        response = await self._trade_forward_client.send_request(request)
        self.logger.info(f"下发创建交易 strategy_id={strategy_id}, response:{response}")
        return response.success if response else False

    async def handle_sub_event(self, target_id: str, req: GlobalMessageRequest) -> GlobalMessageReply:
        """SubWorker上报账户事件，返回标准 GlobalMessageReply"""
        self.logger.info(f"收到订阅事件 target={target_id}, req={req}")
        try:
            if req.type == ConnectorMessageType.ACCOUNT_EVENT.value:
                evt = UserEvent(**req.data)
                if self._sub_callback:
                    await self._sub_callback(evt)
                return GlobalMessageReply(
                    req_id=req.req_id,
                    target_id=req.target_id,
                    type=req.type,
                    success=True
                )
            else:
                self.logger.error(f"未知订阅事件 target={target_id}, req={req}")

            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=False,
                error="unknown sub event"
            )
        except Exception as e:
            self.logger.exception("handle_sub_event error")
            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=False,
                error=str(e)
            )

    async def handle_trade_event(self, target_id: str, req: GlobalMessageRequest) -> GlobalMessageReply:
        """TradeWorker上报交易事件，返回标准 GlobalMessageReply"""
        # self.logger.info(f"收到交易事件 req={req},")
        try:
            if req.type == ConnectorMessageType.TRADE_EVENT.value:
                msg = WsMessageResponse(**req.data)
                if self._trade_callback:
                    await self._trade_callback(msg)
                return GlobalMessageReply(
                    req_id=req.req_id,
                    target_id=req.target_id,
                    type=req.type,
                    success=True
                )
            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=False,
                error="unknown trade event"
            )
        except Exception as e:
            self.logger.exception("handle_trade_event error")
            return GlobalMessageReply(
                req_id=req.req_id,
                target_id=req.target_id,
                type=req.type,
                success=False,
                error=str(e)
            )

    async def place_order(self, place_order: PlaceOrderRequest) -> Optional[str]:
        """下发报单指令到 TradeWorker"""
        strategy_id = place_order.strategy_id
        request = GlobalMessageRequest(
            type=ConnectorMessageType.PLACE_ORDER.value,
            target_id=strategy_id,
            data=place_order.to_dict(),
        )
        response = await self._trade_forward_client.send_request(request)
        self.logger.info(f"下发报单 strategy_id={strategy_id}, response: {response}")
        if response is None:
            self.logger.error("place_order: 转发客户端返回 response 为空")
            return None

        if not response.success:
            self.logger.error(f"place_order: 响应失败: {response.error}")
            return None

        return response.data.get("order_id")

    async def cancel_order(self, cancel_req: CancelOrderRequest) -> bool:
        """下发撤单指令到 TradeWorker"""
        strategy_id = cancel_req.strategy_id
        request = GlobalMessageRequest(
            target_id=strategy_id,
            type=ConnectorMessageType.CANCEL_ORDER.value,
            data=cancel_req.to_dict(),
        )
        response = await self._trade_forward_client.send_request(request)
        self.logger.info(f"下发撤单 response:{response} strategy_id={strategy_id}, cancel_req={cancel_req}")
        if response is None:
            self.logger.error("cancel_order: 转发客户端返回 response 为空")
            return False

        return response.success

    async def get_position_risk(self, config: PositionRiskQuery) -> Optional[List[Dict[str, Any]]]:
        strategy_id = config.strategy_id
        request = GlobalMessageRequest(
            target_id=strategy_id,
            type=ConnectorMessageType.GET_POSITION_RISK.value,
            data=config.to_dict(),
        )
        response = await self._trade_forward_client.send_request(request)
        # self.logger.info(f"查询持仓风险 response:{response} strategy_id={strategy_id}, config={config}")
        if response is None:
            self.logger.error("position_risk: 转发客户端返回 response 为空")
            return None

        if not response.success:
            self.logger.error(f"get_position_risk error: {response.error}")
            return None

        return response.data