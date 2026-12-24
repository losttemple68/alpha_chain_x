# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional

from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.models.enums.exchange_enum import ProductType
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.internal.exchange.market import ExchangeAccountConfig
from alpha_chain_x.models.pydantic_models.request.account_request import (
    ApiKeyUpdateNameRequest,
    BindApiKeysRequest,
    UnbindApiKeysRequest,
)
from alpha_chain_x.models.pydantic_models.response.account_response import ApiKeysResponse, UserAssetResponse
from alpha_chain_x.repository.account.user_api_keys_repo import UserApiKeysRepo
from alpha_chain_x.repository.strategy.instance_repo import StrategyInstanceRepo
from alpha_chain_x.services.external.exchange.service.exchange_account_service import ExchangeAccountService
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.auth.password_handler import password_handler


class AccountService:
    """账户服务"""

    async def bind_api_key(self, user_id: int, bind_api_key_data: BindApiKeysRequest) -> int:
        try:
            # 1. 参数验证
            self._validate_api_key_data(bind_api_key_data)

            # 2. 验证API密钥是否已存在
            if await UserApiKeysRepo.get_by_api_key(bind_api_key_data.api_key, user_id):
                raise Exception(MessageKeys.Account.API_KEY_EXIST)

            encrypted_secret = password_handler.encrypt(bind_api_key_data.api_secret)
            if not encrypted_secret:
                raise Exception(MessageKeys.Common.PARAM_ERROR)

            config = ExchangeAccountConfig(
                api_key=bind_api_key_data.api_key,
                api_secret_encrypted=encrypted_secret,
                exchange=bind_api_key_data.exchange,
                passphrase_encrypted=(
                    password_handler.encrypt(bind_api_key_data.passphrase)
                    if bind_api_key_data.passphrase
                    else None
                ),
            )
            service = ExchangeAccountService(config)
            result = await service.fetch_account_info(product_type=ProductType.USDT_FUTURES)
            if not result:
                logger.error(
                    "API密钥绑定失败: 账户验证未通过 - "
                    f"交易所: {bind_api_key_data.exchange}, "
                    f"结果: {result}"
                )
                return False

            # 3. 保存API密钥信息
            return await self.save_api_key_info(user_id, bind_api_key_data)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def unbind_api_key(self, user_id: int, api_info: UnbindApiKeysRequest) -> bool:
        try:
            running_list = await StrategyInstanceRepo.list_by_user_api(user_id, api_info.api_id)
            if running_list:
                raise Exception(MessageKeys.Account.ACTIVE_API_KEY)

            logger.info(f"用户解绑API密钥: {user_id}, {api_info.api_id}")
            return await UserApiKeysRepo.delete(api_info.api_id, user_id)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def get_api_keys(self, user_id: int) -> ApiKeysResponse:
        try:
            api_key_items = await UserApiKeysRepo.list_by_user_id(user_id)
            return ApiKeysResponse(api_keys=api_key_items)
        except Exception as e:
            logger.exception(str(e))
            raise

    def _validate_api_key_data(self, bind_api_key_data: BindApiKeysRequest) -> None:
        if not bind_api_key_data:
            raise Exception(MessageKeys.Common.PARAM_ERROR)

        if not bind_api_key_data.api_key:
            raise Exception(MessageKeys.Account.API_KEY_REQUIRED)

        if not bind_api_key_data.api_secret:
            raise Exception(MessageKeys.Account.API_SECRET_REQUIRED)

        if not bind_api_key_data.exchange:
            raise Exception(MessageKeys.Account.EXCHANGE_REQUIRED)

    async def save_api_key_info(self, user_id: int, bind_api_key_data: BindApiKeysRequest) -> int:
        try:
            api_secret_encrypted = password_handler.encrypt(bind_api_key_data.api_secret)
            if not api_secret_encrypted:
                raise Exception(MessageKeys.Common.PARAM_ERROR)

            passphrase_encrypted = (
                password_handler.encrypt(bind_api_key_data.passphrase)
                if bind_api_key_data.passphrase
                else None
            )

            return await UserApiKeysRepo.save(
                api_key=bind_api_key_data.api_key,
                name=bind_api_key_data.name,
                api_secret_encrypted=api_secret_encrypted,
                exchange=bind_api_key_data.exchange,
                user_id=user_id,
                passphrase_encrypted=passphrase_encrypted,
            )
        except Exception as e:
            logger.exception(str(e))
            raise

    async def update_api_key_name(
        self,
        user_id: int,
        api_id: int,
        request: ApiKeyUpdateNameRequest,
    ) -> bool:
        try:
            return await UserApiKeysRepo.update_api_key_name(api_id, user_id, request.name)
        except Exception as e:
            logger.exception(str(e))
            raise

    async def fetch_user_asset(self, user_id: int, api_id: int) -> UserAssetResponse:
        try:
            api_info: Optional[UserApiKeyDTO] = await UserApiKeysRepo.get_by_api_id(api_id, user_id)
            if not api_info:
                raise Exception(MessageKeys.Account.API_KEY_NOT_EXIST)

            config = ExchangeAccountConfig(
                api_key=api_info.api_key,
                api_secret_encrypted=api_info.api_secret_encrypted,
                exchange=api_info.exchange,
                passphrase_encrypted=api_info.passphrase_encrypted,
            )
            service = ExchangeAccountService(config)
            account_info = await service.fetch_account_info(product_type=ProductType.USDT_FUTURES)
            if not account_info:
                raise Exception(MessageKeys.Account.API_VERIFY_FAILED)

            asset = UserAssetResponse(
                api_id=api_id,
                account_info=account_info,
            )
            return asset
        except Exception as e:
            logger.exception(str(e))
            raise
