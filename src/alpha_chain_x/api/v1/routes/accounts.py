# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Depends
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.models.pydantic_models.request.account_request import (
    ApiKeyUpdateNameRequest,
    BindApiKeysRequest,
    UnbindApiKeysRequest,
)
from alpha_chain_x.services.user.account_service import AccountService
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.utils.auth.dependencies import get_current_user_id
from alpha_chain_x.models.pydantic_models.response.account_response import (
    ApiKeysResponse,
    BindApiKeyResponse,
    UserAssetResponse,
)
from alpha_chain_x.infrastructure.logging.logger_factory import logger


router = APIRouter(tags=["帐户"])


@router.post(
    path="/account/api-keys/bind",
    summary="绑定API密钥",
    description="绑定API密钥",
    response_model=APIResponse[BindApiKeyResponse],
)
@api_handler
async def bind_api_keys(
    api_info: BindApiKeysRequest,
    user_id: int = Depends(get_current_user_id),
) -> APIResponse[BindApiKeyResponse]:
    account_service = AccountService()
    api_key_id = await account_service.bind_api_key(user_id, api_info)
    if not api_key_id or api_key_id <= 0:
        return APIResponse.error(message_key=MessageKeys.Account.BIND_API_KEY_FAILED)

    return APIResponse.success(
        message_key=MessageKeys.Account.BIND_API_KEY_SUCCESS,
        data=BindApiKeyResponse(id=api_key_id),
    )


@router.patch(
    path="/account/api-keys/unbind",
    summary="解绑API密钥",
    description="解绑API密钥",
    response_model=APIResponse[None],
)
@api_handler
async def unbind_api_keys(
    api_info: UnbindApiKeysRequest,
    user_id: int = Depends(get_current_user_id),
) -> APIResponse[None]:
    try:
        logger.info(f"解绑API密钥 | api_info: {api_info}, user_id: {user_id}")
        account_service = AccountService()
        if not await account_service.unbind_api_key(user_id, api_info):
            return APIResponse.error(message_key=MessageKeys.Account.UNBIND_API_KEY_FAILED)

        return APIResponse.success(message_key=MessageKeys.Account.UNBIND_API_KEY_SUCCESS)
    except Exception as e:
        logger.exception(f"解绑API密钥异常 | user_id: {user_id}, err: {str(e)}")
        return APIResponse.error(message_key=MessageKeys.Account.UNBIND_API_KEY_FAILED)


@router.get(
    path="/account/api-keys",
    summary="获取API密钥列表",
    description="获取API密钥列表",
    response_model=APIResponse[ApiKeysResponse],
)
@api_handler
async def get_api_keys(
    user_id: int = Depends(get_current_user_id),
) -> APIResponse[ApiKeysResponse]:
    try:
        account_service = AccountService()
        api_keys = await account_service.get_api_keys(user_id)
        return APIResponse.success(
            message_key=MessageKeys.Account.GET_API_KEYS_SUCCESS,
            data=api_keys,
        )
    except Exception as e:
        logger.exception(f"查询API密钥列表异常 | user_id: {user_id}, err: {str(e)}")
        return APIResponse.error(message_key=MessageKeys.Account.GET_API_KEYS_FAILED)


@router.put(
    path="/account/api-keys/{api_id}/name",
    summary="修改API密钥别名",
    description="仅修改密钥展示名称，不会更新交易所API凭证",
    response_model=APIResponse[None],
)
@api_handler
async def update_api_key_name(
    api_id: int,
    request: ApiKeyUpdateNameRequest,
    user_id: int = Depends(get_current_user_id),
) -> APIResponse[None]:
    account_service = AccountService()
    ok = await account_service.update_api_key_name(user_id, api_id, request)
    if not ok:
        return APIResponse.error(message_key=MessageKeys.Account.UPDATE_API_KEY_NAME_FAILED)

    return APIResponse.success(message_key=MessageKeys.Account.UPDATE_API_KEY_NAME_SUCCESS)


@router.get(
    path="/account/api-keys/asset",
    summary="查询交易所账户资产",
    description="通过已绑定的API密钥，拉取交易所用户资产余额",
    response_model=APIResponse[UserAssetResponse],
)
@api_handler
async def get_exchange_asset(
    api_id: int,
    user_id: int = Depends(get_current_user_id),
) -> APIResponse[UserAssetResponse]:
    account_service = AccountService()
    asset_data = await account_service.fetch_user_asset(user_id, api_id)
    return APIResponse.success(data=asset_data)
