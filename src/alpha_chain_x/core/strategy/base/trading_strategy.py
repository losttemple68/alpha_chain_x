# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
import asyncio
import time
from collections import defaultdict
from decimal import Decimal
from typing import Optional, Any

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.strategy.order.order_task_queue import OrderTaskQueue
from alpha_chain_x.core.strategy.service.factor_service import FactorService
from alpha_chain_x.models.enums.common import LogLevel
from alpha_chain_x.models.enums.grid_enums import OrderSnapRemark
from alpha_chain_x.models.enums.strategy_enums import StrategyLogType
from alpha_chain_x.models.pydantic_models.internal.connector.connector_requests import (
    CancelOrderRequest,
    CreateSubscriptionConfig,
    PlaceOrderRequest,
    TradeClientConfig,
)
from alpha_chain_x.models.pydantic_models.internal.strategy.snap_meta import AnyOrderSnapContent
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import (
    StrategyPositionListResp,
    StrategyRiskResp,
)
from alpha_chain_x.models.pydantic_models.response.strategy.order_snap_response import OrderSnapItem
from alpha_chain_x.repository.order.order_snap_repo import OrderSnapRepo
from alpha_chain_x.repository.strategy.log_repo import StrategyLogRepo
from alpha_chain_x.services.connector.connector_service import ConnectorService
from .executor import BaseExecutor
from alpha_chain_x.core.strategy.manager.order_manager import OrderManager
from alpha_chain_x.core.strategy.service.profit_service import ProfitService
from alpha_chain_x.core.strategy.service.market_service import MarketService
from alpha_chain_x.core.strategy.risk.monitor import RiskMonitor
from alpha_chain_x.models.enums.exchange_enum import (
    PositionSide,
    Exchange,
    ProductType,
    UserEventType,
    WsMethodCommon,
)
from alpha_chain_x.models.enums.order_enum import OrderOperateType, OrderType, OrderStatus, OrderSide
from alpha_chain_x.models.pydantic_models.internal.exchange.order import (
    FundingFee,
    OrderUpdateData,
    UserEvent,
    WsMessageResponse,
)
from alpha_chain_x.models.enums.consts import StrategyEvent
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.utils.order_utils import generate_client_order_id
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client


STOP_WAIT_TIMEOUT: float = 10       # 兜底总超时，秒
POLL_INTERVAL: float = 0.5         # 轮询检查间隔，秒

class BaseTradingStrategy(BaseExecutor):
    """基础交易策略"""

    def __init__(self, strategy_instance: StrategyRunningParams, api_info: UserApiKeyDTO):
        super().__init__(strategy_instance, api_info)

        # ==================== 交易所 & 产品信息 ====================
        self.exchange: Exchange = api_info.exchange if api_info else Exchange.BINANCE

        # ===================== 核心服务 =====================
        self.market_service: MarketService = MarketService(self)    # 行情服务
        self.order_manager: OrderManager = OrderManager(self)       # 订单管理
        self.profit_service: ProfitService = ProfitService(self)    # 利润服务
        self.risk_monitor: RiskMonitor = RiskMonitor(self)          # 风控服务
        self.factor_service: FactorService = FactorService(self)    # 因子服务
        self.task_queue = OrderTaskQueue(self.logger)
        # ==========================================================
        self._connector = ConnectorService(api_info=api_info, strategy_id=self.strategy_id, logger=self.logger)
        self._connector.register_sub_callback(self._on_account_update)
        self._connector.register_trade_callback(self._on_trade_callback)

        self.redis_client: Optional[Any] = None

        # 事件队列
        self._event_listeners = defaultdict(list)


    def on(self, event_name: StrategyEvent, callback):
        self._event_listeners[event_name].append(callback)

    async def emit(self, event_name: StrategyEvent, *args, **kwargs):
        for callback in self._event_listeners.get(event_name, []):
            try:
                await callback(*args, **kwargs)
            except Exception as e:
                self.logger.exception(f"Callback error: {callback.__name__}: {e}")

    async def _execute_safely(self, func, *args, **kwargs):
        return await self.task_queue.execute_safely(func, *args, **kwargs)

    # ==================== 初始化 & 恢复 ==================================
    async def initialize(self):
        """异步初始化"""
        self.logger.info("初始化交易所")
        await self.market_service.initialize()
        await self.order_manager.initialize()
        await self.profit_service.initialize()
        await self.risk_monitor.initialize()

        self.redis_client = await get_redis_client()
        await self.task_queue.start()

        await self._init_real_time_trade()

    async def _init_real_time_trade(self):
        await self._connector.start()
        await self._init_trade()
        await self._init_subscription()

    async def _init_subscription(self):
        try:
            if not self.api_info:
                self.logger.warning("No api info")
                return

            sub_cfg = CreateSubscriptionConfig(
                exchange=self.exchange.value,
                api_key=self.api_info.api_key,
                api_secret_encrypted=self.api_info.api_secret_encrypted if self.product_type == ProductType.SPOT else None,
                product_type=self.product_type.value,
                strategy_id=self.strategy_id
            )
            ok = await self._connector.on_create_subscription(config=sub_cfg)
            if not ok:
                raise RuntimeError("SubWorker 创建订阅返回失败")

            return True
        except Exception as e:
            self.logger.exception(f"Failed to initialize subscription: {str(e)}")
            return False

    async def _on_account_update(self, account_data: UserEvent):
        self.logger.info(f'event={account_data.event}  account_data:{account_data.data}')
        if account_data.symbol != self.symbol:
            return

        if account_data.event == UserEventType.ORDER_TRADE_UPDATE:
            order_data = OrderUpdateData.model_validate(account_data.data)
            await self.on_order_update(order_data)
        elif account_data.event == UserEventType.FUNDING_FEE:
            funding_data = FundingFee.model_validate(account_data.data)
            await self.on_funding_fee(funding_data)

    async def on_funding_fee(self, funding_data: Optional[FundingFee]):
        if not funding_data:
            return

        await self.profit_service.update_funding_fee(funding_data)

    async def on_order_update(
        self,
        order_data: Optional[OrderUpdateData],
        position_side: Optional[PositionSide] = None
    ):
        if not order_data:
            self.logger.warning("Invalid order data")
            return

        # 1. 处理策略订单
        is_strategy_order = await self.order_manager.on_order_update(order_data, position_side)
        self.logger.debug(f"is_strategy_order:{is_strategy_order}, order_status:{order_data.order_status}")
        # 2. 策略逻辑，这里不管什么状态都触发，由策略自己决定是否处理
        if is_strategy_order and order_data.order_status in [OrderStatus.FILLED, OrderStatus.CANCELED]:
            self.logger.debug(f"on_order_update-----is_strategy_order:{is_strategy_order}---order_status:{order_data.order_status}")
            await self.emit(StrategyEvent.ORDER_FILLED, order=order_data)

        # 3. 策略停止, 资源的清理在callback中由engine调度
        if self.status == StrategyInstanceStatus.STOPPING:
            has_pending = self.order_manager.has_pending_orders()
            has_position = len(self.order_manager.get_active_order_ids()) > 0

            if not has_pending and not has_position:
                self.logger.info("✅ 停止完成：无挂单、无持仓, 进入父类停止逻辑")
                await self._on_exit()

    async def start(self):
        self.logger.info(f"启动策略------当前策略状态:{self.status}")
        await self.initialize()
        if self.status == StrategyInstanceStatus.WAITING:
            await self.set_status(StrategyInstanceStatus.RUNNING)
            await self._save_strategy_log(StrategyLogType.START)

    async def stop(self):
        try:
            self.logger.info("=== 开始安全停止策略 ===")
            if not self.api_info:
                raise Exception("api_info未初始化，无法执行停止策略")

            await self._save_strategy_log(
                StrategyLogType.STOP, 
                message="开始安全停止策略：准备撤单与平仓",
                log_level=LogLevel.WARNING 
            )

            has_pending = self.order_manager.has_pending_orders()
            has_active_positions = self.order_manager.has_active_orders()
            # 1. 撤销所有挂单（杜绝新开仓）
            self.logger.info("2. 撤销全部挂单...")
            if has_pending:
                await self.cancel_all_pending_orders()

            # 2. 平仓所有持仓
            self.logger.info("3. 平仓全部持仓...")
            if has_active_positions:
                await self.close_all_positions()

            if not self._has_remaining_work():
                self.logger.info("✅ 停止完成：无挂单、无持仓")
                await self._on_exit()
                return

            self.logger.info("✅ 停止中：等待挂单撤销 & 持仓平仓完成")
            completed: bool = await self._wait_for_empty_position(
                timeout=STOP_WAIT_TIMEOUT,
                poll_interval=POLL_INTERVAL
            )
            if completed:
                self.logger.info("✅ 撤单&平仓已全部完成，正常停止")
            else:
                self.logger.warning(
                    f"⚠️ 停止等待超时({STOP_WAIT_TIMEOUT}s)，未收到交易所完成回执，执行强制兜底停止"
                )

            await self._save_strategy_log(StrategyLogType.STOP, message="策略正常停止")
            await self.task_queue.stop()
            await self._on_exit()
        except Exception as e:
            self.logger.error(f"❌ 策略停止失败: {str(e)}")

    async def unbind(self):
        try:
            self.logger.info("=== 开始解绑策略（立即解绑，不撤单、不平仓、不等待）===")
            if not self.api_info:
                raise Exception("api_info未初始化，无法执行解绑")

            self.logger.info("✅ 立即解绑：不再管控交易所挂单与持仓，交由外部自行处理")
            await self._save_strategy_log(
                StrategyLogType.STOP, 
                message="✅ 策略已解绑：放弃对当前挂单与持仓的管控，交由外部处理",
                log_level=LogLevel.WARNING
            )
            await self._on_exit(StrategyInstanceStatus.UNBOUND)
            self.logger.info("✅ 解绑完成")
        except Exception as e:
            self.logger.error(f"❌ 策略解绑失败: {str(e)}")

    def _has_remaining_work(self) -> bool:
        """是否还有未完成的挂单或持仓"""
        return (
            self.order_manager.has_pending_orders()
            or self.order_manager.has_active_orders()
        )

    async def _wait_for_empty_position(self, timeout: float, poll_interval: float) -> bool:
        """轮询等待挂单、持仓清空；超时返回False"""
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            self.logger.debug(f"等待挂单、持仓清空中...has_remaining_work:{self._has_remaining_work()}")
            if not self._has_remaining_work():
                return True

            await asyncio.sleep(poll_interval)
        return False

    async def pause(self):
        """暂停：统一状态版"""
        # 第一步：直接切出 RUNNING，循环立刻停止
        self.logger.info(f"=== 暂停策略 ===, current status: {self.status}")
        await self.set_status(StrategyInstanceStatus.PAUSED)  # type: ignore
        await self._save_strategy_log(
            StrategyLogType.PAUSE, 
            message="用户或系统发起暂停，正在撤销开仓挂单"
        )
        # 第二步：撤消开仓的挂单
        await self.cancel_all_open_pending_orders()

    async def _pre_stop(self) -> None:
        self.logger.info(f"[{self.strategy_id}]：软停开始")
        return

    async def _close_self_resources(self) -> None:
        try:
            await self.risk_monitor.stop()
            self.logger.info(f"[{self.strategy_id}] risk_monitor 已停止")
        except Exception as e:
            self.logger.exception(f"[{self.strategy_id}] risk_monitor 停止异常: {e}")

        try:
            await self._connector.shutdown()
            self.logger.info(f"[{self.strategy_id}] connector 已关闭")
        except Exception as e:
            self.logger.exception(f"[{self.strategy_id}] connector 关闭异常: {e}")

        await super()._close_self_resources()

    async def _place_single_order(
        self,
        side: OrderSide,
        quantity: Decimal,
        order_type: OrderType,
        position_side: PositionSide,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None,
        **kwargs
    ) -> str | None:
        """下单"""
        try:
            return await self._execute_safely(
                self._place_order_common,
                side=side,
                quantity=quantity,
                order_type=order_type,
                position_side=position_side,
                price=price,
                client_order_id=client_order_id,
                **kwargs
            )

        except Exception as e:
            self.logger.exception(f"下单失败: {str(e)}")
            return None

    async def cancel_order(self, order_id: str) -> bool:
        cancel_order = self.order_manager.get_order(order_id)
        cancel_req = CancelOrderRequest(
            api_key=self.api_info.api_key,
            order_id=order_id,
            strategy_id=self.strategy_id,
            symbol=self.symbol,
            product_type=self.product_type,
            new_client_order_id=cancel_order.client_order_id,
        )
        return await self._connector.cancel_order(cancel_req)

    async def _place_order_common(
        self,
        side: OrderSide,
        quantity: Decimal,
        order_type: OrderType,
        position_side: PositionSide,
        price: Optional[Decimal] = None,
        client_order_id: Optional[str] = None,
        **kwargs
    ) -> str | None:
        """下单公共逻辑"""
        valid, adjusted_quantity, err = self.market_service.check_order_quantity(quantity)
        if not valid:
            self.logger.error(f"下单数量校验失败: {err}, 原始数量={quantity}")
            return None

        client_order_id = client_order_id or generate_client_order_id(exchange=self.exchange, symbol=self.symbol)  # type: ignore
        # 市价单强制置空价格
        if order_type == OrderType.MARKET:
            price = None

        adjusted_price: Optional[Decimal] = None
        # 限价单存在价格，执行价格对齐校验
        if price is not None:
            valid_price, adjusted_price, price_err = self.market_service.check_order_price(price)
            if not valid_price:
                self.logger.error(f"下单价格校验失败: {price_err}, 原始价格={price}")
                return None

        self.logger.debug(
            f"下单参数: symbol={self.symbol}, position_side={position_side}, "
            f"side={side}, quantity={adjusted_quantity}, price={adjusted_price}, order_type={order_type}, "
            f"client_order_id={client_order_id}"
        )

        try:
            if not self.api_info:
                self.logger.error("未配置交易所信息")
                return None

            place_order = PlaceOrderRequest(
                api_key=self.api_info.api_key,
                symbol=self.symbol,
                side=side,
                position_side=position_side,
                quantity=adjusted_quantity,
                strategy_id=self.strategy_id,
                price=adjusted_price,
                order_type=order_type,
                client_order_id=client_order_id,
                product_type=self.product_type
            )
            order_id = await self._connector.place_order(place_order)
            self.logger.debug(f"下单成功: {order_id}")
            return client_order_id
        except Exception as e:
            self.logger.error(f"下单失败: {e}")
            # 仅开单失败时设置暂停状态（平仓失败不影响策略状态）
            if side == OrderSide.BUY:
                await self.set_status(StrategyInstanceStatus.PAUSED)  # type: ignore

            return None

    async def close_single_position(
        self,
        order_id: str,
        limit_price: Optional[Decimal] = None
    ) -> bool:
        """平单"""
        try:
            order_data = self.order_manager.get_order(order_id)
            if not order_data:
                self.logger.error(f"未找到订单: {order_id}")
                return False

            # 1.获取订单数量
            quantity = order_data.executed_qty
            if quantity <= 0:
                self.logger.error(f"无效的订单数量: {quantity}")
                return False

            # 2.确定平仓方向（与开仓方向相反）
            close_side = OrderSide.SELL if order_data.position_side == PositionSide.LONG else OrderSide.BUY
            # 3. 生成平仓订单ID
            close_order_id = generate_client_order_id(open_client_order_id=order_data.client_order_id)
            # 4. 自动判断：限价 / 市价
            order_type = OrderType.LIMIT if limit_price else OrderType.MARKET
            price = limit_price if limit_price else None

            # 5. 统一下单
            result = await self._place_order_common(
                side=close_side,
                quantity=quantity,
                order_type=order_type,
                position_side=order_data.position_side,
                price=price,
                client_order_id=close_order_id
            )
            self.logger.debug(f"市价平仓订单结果: {result}")
            return True
        except Exception as e:
            self.logger.exception(f"平仓操作失败: {str(e)}")
            return False

    async def close_all_positions(self, limit_price: Optional[Decimal] = None) -> bool:
        """
        一键平仓所有持仓：一笔一笔平，保证数据严格对应
        不传 limit_price = 市价平仓
        传 limit_price = 限价平仓
        """
        try:
            active_positions = self.order_manager.get_active_order_ids()
            if not active_positions:
                self.logger.warning("无持仓")
                return False

            # 复制一份，防止遍历过程中列表被修改
            success_count = 0
            failed_count = 0

            # 【核心】一笔一笔平仓，保证一一对应
            for order_id in active_positions:
                try:
                    if await self.close_single_position(
                        order_id=order_id,
                        limit_price=limit_price
                    ):
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception as e:
                    self.logger.error(f"单币平仓失败 order_id={order_id}: {str(e)}")
                    failed_count += 1

            self.logger.info(
                f"✅ 一键平仓完成 | 成功:{success_count} 笔 | 失败:{failed_count} 笔"
            )
            return failed_count == 0

        except Exception as e:
            self.logger.exception(f"close_all_positions 平仓异常: {str(e)}")
            return False

    async def cancel_all_open_pending_orders(self, side: Optional[PositionSide] = None) -> list[str]:
        """批量撤销所有开仓挂单（平仓挂单保留）"""
        ids = self.order_manager.get_pending_open_order_ids(side)
        for order_id in ids:
            await self.cancel_order(order_id)
        return ids

    async def cancel_all_close_pending_orders(self, side: Optional[PositionSide] = None) -> list[str]:
        """批量撤销所有平仓挂单（开仓挂单保留）"""
        ids = self.order_manager.get_pending_close_order_ids(side)
        for order_id in ids:
            await self.cancel_order(order_id)
        return ids

    async def cancel_all_pending_orders(self) -> list[str]:
        """批量撤销所有挂单（开仓挂单 + 平仓挂单）"""
        if not self.api_info:
            self.logger.warning("api_info未初始化，无法执行撤销全部挂单")
            return []

        open_canceled = await self.cancel_all_open_pending_orders()
        close_canceled = await self.cancel_all_close_pending_orders()
        return open_canceled + close_canceled

    # ==================== 公共函数 ====================
    async def get_strategy_risk_overview(self) -> StrategyRiskResp:
        """获取策略持仓风险"""
        data = self.risk_monitor.get_position_summary()
        return StrategyRiskResp(
            strategy_id=self.strategy_id,
            **data.__dict__
        )

    async def get_strategy_position_overview(self) -> StrategyPositionListResp:
        """获取策略持仓概览"""
        return self.order_manager.get_strategy_position_overview()

    async def get_current_market_price(self) -> Decimal:
        """获取当前行情价格"""
        return await self.market_service.get_current_market_price()

    async def _init_trade(self):
        try:
            if not self.api_info:
                self.logger.warning("api_info未初始化，无法创建交易客户端")
                return

            config = TradeClientConfig(
                exchange=self.exchange,
                product_type=self.product_type,
                api_key=self.api_info.api_key,
                api_secret_encrypted=self.api_info.api_secret_encrypted,
                strategy_id=self.strategy_id
            )
            ok = await self._connector.on_create_trade(config)
            if not ok:
                raise RuntimeError("TradeWorker 创建交易客户端失败")

        except Exception as e:
            self.logger.exception(f"创建交易客户端失败:{str(e)}")

    async def _on_trade_callback(self, msg: WsMessageResponse):
        if msg.method == WsMethodCommon.ERROR:
            self.logger.error(f"交易客户端错误:{msg.error}")
        if msg.method == WsMethodCommon.ACCOUNT_POSITION:
            self.risk_monitor.on_position_risk_update(msg.data)

    def _get_current_time(self) -> int:
        """
        获取当前时间戳（秒）
        【父类默认】：实盘使用系统时间
        【回测子类】：重写此方法，返回K线时间
        """
        return int(time.time())

    async def get_strategy_debug_snapshot(self) -> dict:
        """获取策略调试快照"""
        snapshot = {
            "strategy_id": self.strategy_id,
            "status": self.status,
            "risk_overview": await self.get_strategy_risk_overview(),
            "position_overview": await self.get_strategy_position_overview(),
            "profit_summary": await self.profit_service.get_profit_summary(),
            "market_price": await self.get_current_market_price(),
            "risk_rate": self.risk_monitor.get_risk_rate(),
        }
        return snapshot

    async def _build_order_snap_content(self) -> AnyOrderSnapContent:
        """子类重写：组装策略专属快照内容"""
        raise NotImplementedError("subclass must implement _build_order_snap_content")

    async def _build_order_snap(
        self,
        event_note: OrderSnapRemark,
        client_order_id: str,
        operate_type: OrderOperateType,
        snap_content: Optional[AnyOrderSnapContent] = None,
    ) -> bool:
        if snap_content is None:
            snap_content = await self._build_order_snap_content()

        self.logger.info(f"订单快照: client_order_id:{client_order_id}")
        indicators = self.factor_service.indicators
        current_price = await self.get_current_market_price()
        order_snap_item = OrderSnapItem(
            user_id=self.user_id,
            strategy_id=self.strategy_id,
            client_order_id=client_order_id if client_order_id else "",
            current_price=current_price if current_price else DECIMAL_ZERO,
            current_indicators=indicators,
            operate_type=operate_type,
            exchange=self.exchange,
            symbol=self.symbol,
            product_type=self.product_type,
            position_side=self.position_side,
            position_list=self.order_manager.get_strategy_position_group_base(),
            snap_remark=event_note,
            remark=event_note.desc,
            snap_content=snap_content,
        )
        return await OrderSnapRepo.create(order_snap_item)

    async def _save_strategy_log(
        self,
        log_type: StrategyLogType,
        message: str = "",
        extra: Optional[dict] = None,
        log_level: Optional[LogLevel] = None
    ) -> None:
        title = log_type.title
        level = log_level or log_type.default_level

        await StrategyLogRepo.write(
            user_id=self.user_id,
            api_id=self.api_id,
            strategy_id=self.strategy_id,
            log_type=log_type,
            log_level=level,
            symbol=self.symbol,
            product_type=self.product_type,
            instance_status=self.status,
            title=title,
            message=message,
            extra=extra,
        )