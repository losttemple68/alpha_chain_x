# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from abc import ABC, abstractmethod
import asyncio
from decimal import Decimal
from typing import Coroutine, Optional

from alpha_chain_x.infrastructure.logging.uvic_logger import UvicLogger
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import (
    StrategyPositionListResp,
    StrategyRiskResp,
    StrategyRunningMetaBase,
)
from alpha_chain_x.config.settings import settings
from alpha_chain_x.models.enums.exchange_enum import PositionSide, ProductType, Symbol
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus
from alpha_chain_x.repository.strategy.instance_repo import StrategyInstanceRepo


class BaseExecutor(ABC):
    """
    策略执行器基类
    负责：生命周期、参数、状态、交易所连接、运行逻辑
    """

    def __init__(self, strategy_instance: StrategyRunningParams, api_info: UserApiKeyDTO):
        # 核心标识
        self.user_id: int = strategy_instance.user_id
        self.api_id: int = strategy_instance.api_id
        self.symbol: Symbol = Symbol(strategy_instance.symbol)
        self.product_type: ProductType = strategy_instance.product_type
        self.leverage: int = strategy_instance.leverage
        self.initial_capital: Decimal = strategy_instance.initial_capital
        self.max_hold_orders: int = strategy_instance.max_hold_orders
        self.position_side: PositionSide = strategy_instance.position_side

        self.strategy_id: str = strategy_instance.strategy_id
        self.config_id: str = strategy_instance.config_id
        self.code: str = strategy_instance.code
        self.instance_name = strategy_instance.instance_name
        self.start_time = strategy_instance.start_time

        self.status: StrategyInstanceStatus = strategy_instance.status
        self.available_balance: Decimal = strategy_instance.available_balance

        # 策略参数
        self.params: Optional[dict] = strategy_instance.params
        self.api_info: UserApiKeyDTO = api_info
        self.exchange_client = None

        # 运行时
        self._running: bool = False
        self._closed: bool = False
        self._stop_event: asyncio.Event = asyncio.Event()
        self._bg_tasks_grace: set[asyncio.Task] = set()
        self._bg_tasks_force: set[asyncio.Task] = set()
        self._exit_callback = None

        self.enable_debug_print: bool = False
        self._init_logger()
        self.logger.info(f"product_type={self.product_type}, init status={self.status}, leverage={self.leverage}, capital={self.initial_capital}")

    def _init_logger(self):
        self.logger = UvicLogger(
            name=f"strategy_exec_{self.strategy_id}",
            level=settings.LOG_LEVEL,
            log_file=f"logs/strategy_log/{self.strategy_id}.log",
        )

    def _logger_debug_dump(self, msg: str):
        if self.enable_debug_print:
            self.logger.debug(msg)

    def set_debug_print(self, enable: bool):
        self.enable_debug_print = enable
        self.logger.info(f"debug_print={enable}")

    def register_exit_callback(self, callback):
        self.logger.info("register exit callback")
        self._exit_callback = callback

    def spawn(self, coro: Coroutine, *, name: str | None = None, graceful: bool = False) -> asyncio.Task:
        loop = asyncio.get_running_loop()
        task = loop.create_task(coro, name=name)
        if graceful:
            self._bg_tasks_grace.add(task)
        else:
            self._bg_tasks_force.add(task)

        def done_cb(t: asyncio.Task):
            self._bg_tasks_grace.discard(t)
            self._bg_tasks_force.discard(t)
            if t.exception():
                self.logger.exception(f"bg_task {t.get_name()} exception", exc_info=t.exception())

        task.add_done_callback(done_cb)
        self.logger.info(f"spawn {name}, graceful={graceful}")
        return task

    async def set_status(self, new_status: StrategyInstanceStatus):
        current = self.get_status()
        if current == new_status:
            self.logger.warning(f"status unchanged {current} -> {new_status}")
            return

        try:
            self.logger.info(f"status change {current} -> {new_status}")
            if current not in new_status.allowed_from:
                raise ValueError(new_status.error_msg)
            await self._apply_memory_status(new_status)
            await self._run_status_callback(new_status)
            await self._persist_status(new_status)
        except Exception as e:
            self.logger.exception(f"status change failed {current} -> {new_status}")
            raise e

    async def _apply_memory_status(self, new_status: StrategyInstanceStatus):
        self.status = new_status

    async def _run_status_callback(self, new_status: StrategyInstanceStatus):
        if cb_name := new_status.callback:
            await getattr(self, cb_name)()

    async def _persist_status(self, status: StrategyInstanceStatus):
        if status not in (StrategyInstanceStatus.STOPPING, StrategyInstanceStatus.UNBINDING):
            await self._save_status_to_db(status)

    def get_status(self) -> StrategyInstanceStatus:
        return self.status

    async def close_resources(self) -> None:
        if self._closed:
            return
        self._closed = True

        await self._safe_run(self._pre_stop, "pre_stop")
        self._running = False
        self._stop_event.set()

        async def bg_shutdown_worker():
            grace_tasks = list(self._bg_tasks_grace)
            if grace_tasks:
                done, pending = await asyncio.wait(grace_tasks, timeout=1.2)
                self.logger.info(f"grace shutdown done={len(done)}, pending={len(pending)}")
                for t in pending:
                    self._bg_tasks_force.add(t)
                    self._bg_tasks_grace.discard(t)
            await self._cancel_bg_tasks()
            await self._safe_run(self._close_self_resources, "close_self_resources")
            self.logger.info("bg shutdown finish")

        asyncio.create_task(bg_shutdown_worker())
        self.logger.info("close_resources submitted bg shutdown worker")

    async def _pre_stop(self) -> None:
        return

    async def _close_self_resources(self) -> None:
        return

    async def _cancel_bg_tasks(self) -> None:
        tasks = list(self._bg_tasks_force)
        if not tasks:
            return
        self.logger.info(f"cancel force tasks count={len(tasks)}")
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._bg_tasks_force.clear()

    async def _safe_run(self, fn, tag: str) -> None:
        try:
            await fn()
        except Exception as e:
            self.logger.exception(f"hook {tag} err: {e}")

    @abstractmethod
    async def start(self):
        pass

    @abstractmethod
    async def stop(self):
        pass

    @abstractmethod
    async def unbind(self):
        pass

    @abstractmethod
    async def pause(self):
        pass

    @abstractmethod
    async def initialize(self):
        pass

    @abstractmethod
    async def get_strategy_risk_overview(self) -> StrategyRiskResp:
        pass

    @abstractmethod
    async def get_strategy_position_overview(self) -> StrategyPositionListResp:
        pass

    @abstractmethod
    async def get_strategy_debug_snapshot(self) -> dict:
        pass

    async def _on_exit(self, status: StrategyInstanceStatus = StrategyInstanceStatus.STOPPED):
        try:
            await self.close_resources()
        except Exception as e:
            self.logger.exception("close_resources err in _on_exit")

        if self._exit_callback:
            try:
                await self._exit_callback(self.strategy_id, status)
            except Exception as e:
                self.logger.exception("_exit_callback err")

        try:
            await self.logger.close()
        except Exception as e:
            self.logger.error("logger close err")

    async def _save_status_to_db(self, status: StrategyInstanceStatus):
        """持久化策略实例状态到数据库，失败仅日志告警，不中断策略主流程"""
        try:
            ok = await StrategyInstanceRepo.save_status_to_db(self.strategy_id, status)
            if not ok:
                self.logger.warning("save status to db: strategy instance not found")
        except Exception:
            self.logger.exception("save status to db raised exception")

    def _get_running_meta_base(self) -> StrategyRunningMetaBase:
        return StrategyRunningMetaBase(
            strategy_id=self.strategy_id,
            symbol=self.symbol.value,
            code=self.code,
            config_id=self.config_id,
            initial_capital=self.initial_capital,
            instance_name=self.instance_name,
            leverage=self.leverage,
            max_hold_orders=self.max_hold_orders,
            product_type=self.product_type,
            position_side=self.position_side,
            start_time=self.start_time,
            status=self.status,
        )
