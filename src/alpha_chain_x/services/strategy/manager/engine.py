# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Any, Dict, Optional, Type
from redis.asyncio import Redis

from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.core.strategy.base.executor import BaseExecutor
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.enums.meta import (
    ACTION_TARGET_STATUS_MAP,
    StrategyInstanceStatus,
    StrategyOperateAction,
    StrategyType,
)
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.repository.account.user_api_keys_repo import UserApiKeysRepo
from alpha_chain_x.repository.strategy.instance_repo import StrategyInstanceRepo
from alpha_chain_x.services.strategy.exector.grid.futures_grid import FuturesGridStrategy
from alpha_chain_x.services.strategy.exector.grid.spot_grid import SpotGridStrategy


LOCK_EXPIRE_SEC = 30
RESTORE_CONCURRENCY = 8


class StrategyEngine:
    """策略引擎，负责管理多个策略实例（异步版本）"""
    _instance: Optional["StrategyEngine"] = None
    _instance_lock: asyncio.Lock = asyncio.Lock()
    _initialized: bool = False
    _restore_finished: bool = False


    def __init__(self):
        if StrategyEngine._initialized:
            return

        # 全局锁
        self._lock = asyncio.Lock()
        # 策略实例容器：strategy_id -> 实例
        self.strategies: Dict[str, BaseExecutor] = {}
        # 策略任务容器：strategy_id -> asyncio task
        self.strategy_tasks: Dict[str, asyncio.Task] = {}
        self._exiting: set[str] = set()
        self.is_running = True
        StrategyEngine._initialized = True
        logger.info("初始化策略引擎-----------")

    @classmethod
    async def get_instance(cls) -> "StrategyEngine":
        """异步安全的单例获取方法"""
        if cls._instance is None:
            async with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()

        return cls._instance

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)

        return cls._instance

    async def initialize(self):
        if not self.is_running:
            return

        if self._restore_finished:
            logger.info("策略恢复流程已执行，忽略重复调用")
            return

        logger.info("策略引擎开始执行持久化策略恢复流程")
        await self.restore_strategies()
        self._restore_finished = True
        logger.info("策略引擎初始化恢复流程全部完成")

    async def restore_strategies(self):
        sem = asyncio.Semaphore(RESTORE_CONCURRENCY)
        redis: Redis = await get_redis_client()

        strategy_list = await StrategyInstanceRepo.list_running()
        logger.info(f"恢复策略数量: {len(strategy_list)}")
        if not strategy_list:
            logger.info("未找到需要恢复的策略")
            return

        strategy_params_list = [StrategyRunningParams.model_validate(item) for item in strategy_list]

        async def restore_single(params: StrategyRunningParams):
            key = RedisKeyPatterns.STRATEGY_LOCK.format(strategy_id=params.strategy_id)
            try:
                async with sem:
                    acquire_ok = await redis.set(key, 1, nx=True, ex=LOCK_EXPIRE_SEC)
                    if not acquire_ok:
                        logger.info(f"策略[{params.strategy_id}]所有权锁被其他节点持有，跳过恢复")
                        return

                    api_info: Optional[UserApiKeyDTO] = await UserApiKeysRepo.get_by_api_id(params.api_id, params.user_id)
                    if not api_info:
                        logger.error(f"策略[{params.strategy_id}]找不到对应的API信息")
                        await redis.delete(key)
                        return

                    logger.info(f"启动策略: params: {params}  | api_info: {api_info}")
                    strat_ok = await self.start_strategy_instance(params, api_info)
                    if not strat_ok:
                        logger.error(f"策略[{params.strategy_id}]启动失败")
                        await redis.delete(key)
                        return
            except Exception as e:
                logger.exception(str(e))
            finally:
                await redis.delete(key)

        tasks = [asyncio.create_task(restore_single(params)) for params in strategy_params_list]
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("策略恢复流程全部完成")

    async def start_strategy_instance(
        self,
        instance: StrategyRunningParams,
        api_info: UserApiKeyDTO,
    ) -> bool:
        strategy_id = instance.strategy_id
        code = instance.code

        async with self._lock:
            if strategy_id in self.strategies:
                logger.warning(f"已存在策略: {strategy_id}")
                return False

        try:
            # 1. 找到策略类
            logger.info(f"启动策略: {code}, level:{instance.leverage},level_type:{type(instance.leverage)}")
            strategy_cls = StrategyEngine._get_strategy_cls(code, instance.product_type)
            if not strategy_cls:
                raise Exception(f"不支持的策略类型: {code}")

            # 2. 创建策略实例
            strategy = strategy_cls(instance, api_info)

            # 3. 注册停止回调
            strategy.register_exit_callback(self.exit_callback)

            # 4. 创建异步任务并启动策略
            task = asyncio.create_task(
                self._run_strategy(strategy),
                name=f"strategy_task_{strategy_id}"
            )

            # 5. 保存实例
            async with self._lock:
                logger.info(f"保存策略实例: {strategy_id}")
                self.strategies[strategy_id] = strategy
                self.strategy_tasks[strategy_id] = task

            return True
        except Exception as e:
            # 启动失败，清理实例
            async with self._lock:
                self.strategies.pop(strategy_id, None)
                self.strategy_tasks.pop(strategy_id, None)
            raise e

    async def _run_strategy(self, strategy: BaseExecutor):
        from alpha_chain_x.core.global_message.service import get_global_message_service
        strategy_id = strategy.strategy_id
        global_service = await get_global_message_service()
        stop_event = strategy._stop_event
        async def _safe_listen(strategy_id: str, stop_event: asyncio.Event):
            try:
                logger.info(f"listen_global: strategy_id:{strategy_id}, stop_event:{stop_event}")
                await global_service.listen_global(strategy_id, stop_event)
                logger.info(f"[listen] strategy={strategy_id} 收到stop_event，优雅退出")
            except asyncio.CancelledError:
                logger.info(f"策略 {strategy_id} 全局消息监听收到取消")
                raise
            except Exception as ex:
                logger.exception(f"策略 {strategy_id} 全局消息监听异常退出: {ex}")
            logger.info(f"策略 {strategy_id} 全局消息监听正常退出")

        try:
            strategy.spawn(_safe_listen(strategy_id, stop_event), name=f"listen_{strategy_id}", graceful=True)
            logger.info(f"启动策略: {strategy_id}")
            await strategy.start()
        except asyncio.CancelledError:
            logger.info(f"策略任务被取消: {strategy_id}")
            raise
        except Exception as e:
            logger.exception(str(e))
            raise

    async def exit_callback(self, strategy_id: str, status: StrategyInstanceStatus):
        logger.info(f"策略[{strategy_id}]退出回调: {status}")
        async with self._lock:
            if strategy_id in self._exiting:
                logger.warning(f"策略[{strategy_id}]退出回调重复触发，忽略")
                return

            self._exiting.add(strategy_id)
            task = self.strategy_tasks.pop(strategy_id, None)
            strategy = self.strategies.pop(strategy_id, None)

        try:
            if task is not None:
                logger.info(f"task {task}, is_done: {task.done()}")
                if not task.done():
                    logger.info(f"exit_callback 发送取消信号给策略主任务: {strategy_id}")
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        logger.info(f"策略任务已正常取消: {strategy_id}")
                    except Exception as e:
                        logger.exception(f"策略任务等待异常: {e}")
            else:
                logger.info(f"策略[{strategy_id}]任务不存在，无需取消")

            if strategy:
                logger.info(f"清理策略实例: {strategy_id}")
                await strategy.set_status(status)
                logger.info(f"策略资源已清理: {strategy_id}")
        finally:
            async with self._lock:
                self._exiting.discard(strategy_id)


    async def get_strategy(self, strategy_id: str) -> Optional[BaseExecutor]:
        async with self._lock:
            return self.strategies.get(strategy_id)

    async def get_strategy_risk_overview(self, strategy_id: str, data: Optional[Dict[str, Any]]) -> dict:
        strategy = await self.get_strategy(strategy_id)
        if not strategy:
            raise Exception(f"未找到策略实例: {strategy_id}")

        user_id = data.get("user_id") if data else None
        if user_id != strategy.user_id:
            raise Exception(f"无权操作策略: {strategy_id}")

        resp = await strategy.get_strategy_risk_overview()
        if not resp:
            return {}
        try:
            return resp.model_dump()
        except Exception as e:
            logger.exception(f"{e}")
            raise

    async def get_strategy_position_overview(self, strategy_id: str, data: Optional[Dict[str, Any]]) -> dict:
        logger.info(f"获取策略持仓数据: {strategy_id}, data: {data}, {self.strategies.keys()}")
        strategy = await self.get_strategy(strategy_id)
        if not strategy:
            raise Exception(f"未找到策略实例: {strategy_id}")

        resp = await strategy.get_strategy_position_overview()
        logger.info(f"获取策略持仓数据: {strategy_id}, response: {resp}")
        if not resp:
            return {}

        try:
            return resp.model_dump()
        except Exception as e:
            logger.exception(f"{e}")
            raise

    async def strategy_operate(self, strategy_id: str, data: Optional[Dict[str, Any]])->bool:
        try:
            logger.info(f"strategy_id:{strategy_id}, data:{data}")
            user_id = data.get("user_id") if data else None
            operate_raw = data.get("operate") if data else None
            if not operate_raw:
                raise Exception(MessageKeys.Strategy.OPERATE_NOT_SUPPORTED)

            try:
                operate = StrategyOperateAction(operate_raw)
            except ValueError:
                raise Exception(MessageKeys.Strategy.OPERATE_NOT_SUPPORTED)

            status = ACTION_TARGET_STATUS_MAP.get(operate)
            if not status:
                raise Exception(MessageKeys.Strategy.OPERATE_NOT_SUPPORTED_FOR_CURRENT_STATUS)

            strategy = await self.get_strategy(strategy_id)
            if not strategy:
                raise Exception(MessageKeys.Strategy.STRATEGY_INSTANCE_NOT_EXIST)

            if user_id != strategy.user_id:
                raise Exception(MessageKeys.Strategy.STRATEGY_INSTANCE_NOT_YOURS)

            logger.info(f"策略操作: {strategy_id}, {operate}-> {status}")
            await strategy.set_status(status)
            return True
        except Exception as e:
            logger.exception(str(e))
            raise e

    async def get_strategy_debug_snapshot(self, strategy_id: str) -> Optional[dict]:
        strategy = await self.get_strategy(strategy_id)
        if not strategy:
            return None
        try:
            return await strategy.get_strategy_debug_snapshot()
        except Exception as e:
            logger.exception(f"生成策略调试快照序列化失败: {e}")
            raise

    async def set_logger_debug_print(self, strategy_id: str, enable: bool):
        strategy = await self.get_strategy(strategy_id)
        if not strategy:
            raise Exception(f"未找到策略实例: {strategy_id}")

        strategy.set_debug_print(enable)
        logger.info(f"策略[{strategy_id}]日志打印设置为: {enable}")

    @staticmethod
    def _get_strategy_cls(code: str, product_type: ProductType) -> Type[BaseExecutor]:
        GRID_STRATEGY_MAP = {
            ProductType.USDT_FUTURES: FuturesGridStrategy,
            ProductType.SPOT: SpotGridStrategy,
        }
        STRATEGY_ADAPTERS = {
            StrategyType.GRID.code: GRID_STRATEGY_MAP,
        }
        adapter = STRATEGY_ADAPTERS.get(code)
        if adapter is None:
            raise ValueError(f"不支持的策略类型 code: {code}")

        cls = adapter.get(product_type)
        if cls is None:
            raise ValueError(f"网格策略不支持产品类型: {product_type}")
        return cls


async def get_strategy_engine() -> StrategyEngine:
    return await StrategyEngine.get_instance()
