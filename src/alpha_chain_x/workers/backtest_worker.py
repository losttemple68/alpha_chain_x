# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from alpha_chain_x.db.database.session import init_async_database
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.models.enums.common import CacheTTL
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import (
    BacktestParams, BacktestProgressMessage, BacktestResultMessage
)
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.services.strategy.manager.backtest_engine import BacktestEngine
from alpha_chain_x.infrastructure.logging.logger_factory import bt_logger
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus


async def backtest_worker():
    """回测任务消费主进程"""
    bt_logger.info("✅ 回测Worker启动")
    print("✅ 回测Worker启动------------")
    while True:
        try:
            redis = await get_redis_client()
            await _process_one_backtest_task(redis)
        except Exception as e:
            bt_logger.exception(f"❌ 回测任务异常：{e}")
            await asyncio.sleep(1)


async def _process_one_backtest_task(redis):
    """处理单个回测任务"""
    task_data = await redis.brpop(RedisKeyPatterns.BACKTEST_QUEUE, timeout=2)
    if not task_data or len(task_data) < 2:
        return

    _, task_id = task_data

    task_key = RedisKeyPatterns.BACKTEST["TASK"].format(task_id=task_id)
    task_raw = await redis.get(task_key)
    if not task_raw:
        return

    try:
        task = BacktestParams.model_validate_json(task_raw)
    except Exception as e:
        # 坏数据直接丢弃，防止程序崩溃
        bt_logger.error(f"任务 {task_id} 数据格式错误，自动跳过：{str(e)}")
        # 清理坏数据
        await redis.delete(task_key)
        return
    
    bt_logger.info(f"开始执行回测任务：{task_id}")
    status_key = RedisKeyPatterns.BACKTEST["STATUS"].format(task_id=task_id)
    await redis.set(status_key, BacktestStatus.RUNNING, ex=CacheTTL.ONE_DAY.value)

    try:
        result = await _run_backtest_executor(redis, task_id, task)
        await _publish_backtest_finish(redis, task_id, result)
        bt_logger.info(f"✅ 回测任务完成：{task_id}")

    except Exception as e:
        status_key = RedisKeyPatterns.BACKTEST["STATUS"].format(task_id=task_id)
        await redis.set(status_key, BacktestStatus.FAILED, ex=CacheTTL.ONE_DAY.value)
        bt_logger.exception(f"❌ 回测执行失败：{task_id} {str(e)}")


async def _run_backtest_executor(redis, task_id: str, task):
    """执行回测并自动上报进度"""
    async def on_progress(percent: float):
        try:
            key = RedisKeyPatterns.BACKTEST["PROGRESS"].format(task_id=task_id)
            await redis.set(key, str(percent), ex=CacheTTL.ONE_DAY.value)

            msg = BacktestProgressMessage(task_id=task_id, progress=percent)
            await redis.publish(
                RedisKeyPatterns.BACKTEST["CHANNEL"].format(task_id=task_id),
                msg.model_dump_json(ensure_ascii=False)
            )
        except Exception as e:
            bt_logger.exception(f"回测进度发布失败：{str(e)}")

    executor = BacktestEngine()
    executor.set_progress_callback(on_progress)
    return await executor.run(task)


async def _publish_backtest_finish(redis, task_id: str, result):
    """发布回测完成状态、进度、结果消息"""
    # 进度 100%
    if not result:
        return

    progress_key = RedisKeyPatterns.BACKTEST["PROGRESS"].format(task_id=task_id)
    await redis.set(progress_key, "100", ex=CacheTTL.ONE_DAY.value)

    # 状态成功
    status_key = RedisKeyPatterns.BACKTEST["STATUS"].format(task_id=task_id)
    await redis.set(status_key, BacktestStatus.SUCCESS, ex=CacheTTL.ONE_DAY.value)

    msg = BacktestResultMessage(
        task_id=task_id,
        status=BacktestStatus.SUCCESS,
        result=result.model_dump()
    )
    await redis.publish(
        RedisKeyPatterns.BACKTEST["RESULT"].format(task_id=task_id),
        msg.model_dump_json(ensure_ascii=False)
    )


async def main():
    """程序入口"""
    try:
        # 1. 初始化数据库
        init_async_database()
        # 2. 启动回测Worker
        await backtest_worker()
    except KeyboardInterrupt:
        bt_logger.info("🛑 回测Worker已停止")
    except Exception as e:
        bt_logger.exception(f"🛑 回测Worker异常退出：{e}")


if __name__ == "__main__":
    # 启动异步主程序
    asyncio.run(main())