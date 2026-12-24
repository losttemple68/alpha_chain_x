# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.core.global_message.service import get_global_message_service
from alpha_chain_x.models.enums.consts import GlobalMessageRequest, GlobalMessageType
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.internal.exchange.market import ExchangeAccountConfig
from alpha_chain_x.models.pydantic_models.request.admin.strategy_admin_request import ExchangeOrderHistoryRequest
from alpha_chain_x.repository.account.user_api_keys_repo import UserApiKeysRepo
from alpha_chain_x.services.external.exchange.service.exchange_account_service import ExchangeAccountService


class StrategyOpsService:
    """
    策略运维服务
    管理员后台特权操作、调试快照、强制干预、排查接口
    """

    async def get_strategy_debug_snapshot(self, strategy_id: str, user_id: int):
        """
        获取策略完整调试快照（后台运维接口）
        """
        try:
            global_message_request = GlobalMessageRequest(
                type=GlobalMessageType.STRATEGY_DEBUG_SNAPSHOT,
                target_id=strategy_id,
            )
            service = await get_global_message_service()
            result = await service.send_request(global_message_request)
            if result is None:
                raise Exception(MessageKeys.Strategy.RPC_TIMEOUT)

            logger.info(f"debug‑snapshot result:{result}")
            if result.success is not True:
                raise Exception(result.error)
            return result.data
        except Exception as e:
            raise e

    async def set_strategy_debug_print(self, strategy_id: str, enable: bool, user_id: int):
        try:
            global_message_request = GlobalMessageRequest(
                type=GlobalMessageType.STRATEGY_SET_DEBUG_PRINT_ENABLED,
                target_id=strategy_id,
                data={
                    "enable": enable
                }
            )
            service = await get_global_message_service()
            result = await service.send_request(global_message_request)
            if result is None:
                raise Exception(MessageKeys.Strategy.RPC_TIMEOUT)

            logger.info(f"set_debug_print result:{result}")
            if result.success is not True:
                raise Exception(result.error)
            return result.data
        except Exception as e:
            raise e

    async def get_exchange_order_history(self, query: ExchangeOrderHistoryRequest):
        """
        获取交易所订单历史
        """
        try:
            logger.info(f"get_exchange_order_history query:{query}")
            async with get_async_session() as session:
                api_keys = await UserApiKeysRepo.admin_get_raw_info(query.api_id, session)
                if api_keys is None:
                    logger.error(f"get_exchange_order_history api_id:{query.api_id} not found")
                    raise Exception(MessageKeys.Account.API_KEY_NOT_EXIST)

                config = ExchangeAccountConfig(
                    api_key=api_keys.api_key,
                    api_secret_encrypted=api_keys.api_secret_encrypted,
                    passphrase_encrypted=api_keys.passphrase_encrypted,
                    exchange=api_keys.exchange
                )
                account_service = ExchangeAccountService(config)
                return await account_service.get_order_history(
                    query.symbol,
                    query.order_id,
                    query.start_time,
                    query.end_time,
                    query.limit,
                    query.product_type
                )
        except Exception as e:
            raise e
