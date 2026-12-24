# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.connector.trade_proxy_instance import TradeProxyInstance


async def connector_message_loop():
    worker = TradeProxyInstance()
    await worker.start()

    logger.info("✅ TradeWorker 消息循环启动，等待交易指令")
    await worker._listen_task

    logger.info("TradeWorker rpc loop exit, cleaning...")
    await worker.shutdown()


async def connector_worker():
    try:
        await connector_message_loop()
    except Exception:
        logger.exception("[TradeWorker] 顶层异常，消息循环终止")


async def main():
    await connector_worker()


if __name__ == "__main__":
    asyncio.run(main())
