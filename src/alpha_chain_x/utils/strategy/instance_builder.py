# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import secrets
import time
from typing import Any, Dict, Union
from datetime import datetime
from decimal import Decimal
from alpha_chain_x.models.pydantic_models.request.strategy.backtest_request import BacktestTaskCreateRequest
from alpha_chain_x.models.pydantic_models.request.strategy.config_request import CreateStrategyConfigRequest, CreateStrategyInstanceByConfigRequest
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyInstanceParams
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestParams
from src.alpha_chain_x.models import StrategyConfig, StrategyInstance, BacktestJob
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus
from alpha_chain_x.models.enums.meta import  StrategyInstanceStatus


def _simple_uuid7_hex() -> str:
    """纯Python简易实现有序UUIDv7，返回hex字符串"""
    ms = int(time.time() * 1000)
    # 48bit 时间戳 + 固定版本号 + 随机位
    time_hex = f"{ms:012x}"
    rand1 = secrets.token_hex(2)
    rand2 = secrets.token_hex(6)
    # 拼接符合v7格式
    return f"{time_hex[:8]}-{time_hex[8:]}-7{rand1[1:]}-{secrets.token_hex(2)}-{rand2}".replace("-", "")


def generate_strategy_id(user_id: int) -> str:
    uuid7_hex = _simple_uuid7_hex()[:16]
    return f"stg_{user_id}_{uuid7_hex}"


def generate_backtest_task_id() -> str:
    unique_id = _simple_uuid7_hex()[:12]
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"bt_{timestamp}_{unique_id}"


def build_strategy_instance_common(strategy_config: StrategyInstanceParams, target_class):
    """
    通用构造器
    支持传入任意子类：StrategyInstance / BacktestJob
    """
    common_fields = {
        "code": strategy_config.code,
        "exchange": strategy_config.exchange,
        "params": strategy_config.params,
        "user_id": strategy_config.user_id,
        "api_id": strategy_config.api_id,
        "symbol": strategy_config.symbol,
        "product_type": strategy_config.product_type,
        "position_side": strategy_config.position_side,
        "leverage": strategy_config.leverage,
        "initial_capital": strategy_config.initial_capital,
        "max_hold_orders": strategy_config.max_hold_orders,
    }
    return target_class(**common_fields)


def build_strategy_instance(
        strategy_config: StrategyInstanceParams, 
        request: CreateStrategyInstanceByConfigRequest
    ) -> StrategyInstance:
    # 1. 复用公共字段创建实例
    instance =  build_strategy_instance_common(strategy_config, StrategyInstance)

    # 2. 添加实例字段
    instance.strategy_id = generate_strategy_id(strategy_config.user_id)
    instance.config_id = strategy_config.config_id
    instance.instance_name = request.instance_name
    instance.status = StrategyInstanceStatus.WAITING
    instance.available_balance = strategy_config.initial_capital
    instance.profit = Decimal("0")
    instance.start_time = datetime.now() # type: ignore

    return instance


def _build_common_base_fields(
    request: Union[CreateStrategyConfigRequest, BacktestTaskCreateRequest],
    user_id: int,
    exchange: str
) -> Dict[str, Any]:
    """
    抽取公共方法：构建回测/策略配置共用的基础字段
    """
    # 1. 统一校验参数
    params_model = request.validate_params()

    # 2. 统一构建基础字段
    base_fields = {
        "user_id": user_id,
        "api_id": request.api_id,
        "symbol": request.symbol,
        "position_side": request.position_side,
        "product_type": request.product_type,
        "exchange": exchange,
        "leverage": request.leverage,
        "initial_capital": request.initial_capital,
        "max_hold_orders": request.max_hold_orders,
        "code": request.code,
        "params": params_model.model_dump_json() if params_model else None,
    }
    return base_fields


def build_backtest_job(
    request: BacktestTaskCreateRequest,
    user_id: int,
) -> BacktestJob:
    """构建回测任务"""
    base_fields = _build_common_base_fields(request, user_id, request.exchange)

    return BacktestJob(
        **base_fields,
        task_id=generate_backtest_task_id(),
        interval=request.interval,
        job_status=BacktestStatus.PENDING,
        start_ts=request.start_ts,
        end_ts=request.end_ts,
    )


def build_strategy_config_instance(
    request: CreateStrategyConfigRequest,
    user_id: int,
    exchange: str
) -> StrategyConfig:
    """构建策略配置"""
    base_fields = _build_common_base_fields(request, user_id, exchange=exchange)

    return StrategyConfig(
        **base_fields,
        config_name=request.config_name,
    )


def build_backtest_params(
    job: BacktestJob,
    user_id: int
) -> BacktestParams:
    """构建回测参数实体，扩展首选修改此方法"""
    # 1. 动态字段：来自 BacktestJob 的映射（后续新增业务字段放这里）
    dynamic_fields = {
        "api_id": job.api_id,
        "symbol": job.symbol,
        "product_type": job.product_type,
        "position_side": job.position_side,
        "leverage": job.leverage,
        "initial_capital": job.initial_capital,
        "max_hold_orders": job.max_hold_orders,
        "code": job.code,
        "params": job.params,
        "user_id": user_id,
        "exchange": job.exchange,
        "task_id": job.task_id,
        "strategy_id": job.task_id,
        "job_status": job.job_status,
        "interval": job.interval,
        "start_ts": job.start_ts,
        "end_ts": job.end_ts,
    }

    # 2. 固定默认字段：系统预设值、状态、时间等（固定配置放这里）
    fixed_fields = {
        "config_id": "",
        "instance_name": "",
        "status": StrategyInstanceStatus.WAITING,
        "available_balance": job.initial_capital,
        "profit": Decimal("0"),
        "start_time": datetime.now(),
    }

    # 合并字典解包传参
    return BacktestParams(**dynamic_fields, **fixed_fields)