# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.connector.sub_proxy_instance import SubProxyInstance


async def connector_message_loop():
    channel_cfg = RedisKeyPatterns.CONNECTOR_SUB_CHANNEL
    CMD_REQ_CHANNEL = channel_cfg["CONNECTOR_DOWN_REQ"]
    CMD_REPLY_CHANNEL = channel_cfg["CONNECTOR_DOWN_REPLY"]
    UP_REQ = channel_cfg["CONNECTOR_UP_REQ"]
    UP_REP = channel_cfg["CONNECTOR_UP_REPLY"]

    worker = SubProxyInstance(
        event_req_ch=UP_REQ,
        event_rep_ch=UP_REP,
        req_ch=CMD_REQ_CHANNEL,
        rep_ch=CMD_REPLY_CHANNEL
    )
    await worker.start()

    logger.info("✅ SubWorker 消息循环启动，等待订阅指令")

    await worker._listen_task

    logger.info("SubWorker rpc loop exit, cleaning...")
    await worker.shutdown()


async def connector_worker():
    try:
        await connector_message_loop()
    except Exception:
        logger.exception("[SubWorker] 顶层异常，消息循环终止")


async def main():
    await connector_worker()


if __name__ == "__main__":
    asyncio.run(main())
