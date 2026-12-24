# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter, Request
from alpha_chain_x.models.enums.common import CaptchaType
from alpha_chain_x.models.pydantic_models.response.common_response import CaptchaResponse, SupportedMetadataResp
from alpha_chain_x.models.pydantic_models.request.common_request import CaptchaRequest
from alpha_chain_x.services.common.captcha_service import CaptchaService
from alpha_chain_x.core.constants import CaptchaConstants, MessageKeys
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.common.catalog_service import CatalogService


router = APIRouter(tags=["通用"])

@router.post(
    path="/captcha", 
    summary="获取验证码", 
    description="获取验证码",
    response_model=APIResponse[CaptchaResponse]
)
@api_handler
async def get_captcha(captcha_request: CaptchaRequest, request: Request) -> APIResponse[CaptchaResponse]:
    """ 获取验证码 """
    logger.debug(f'获取验证码: {captcha_request}, request_headers:{request.headers}')
    if not CaptchaType.is_valid(captcha_request.captcha_type):
        logger.error(f'无效的验证码类型: {captcha_request.captcha_type}')
        return APIResponse.error(message_key=MessageKeys.Auth.INVALID_CAPTCHA_TYPE)

    captcha_service = CaptchaService()
    success = await captcha_service.send_captcha(captcha_request)
    if not success:
        return APIResponse.error(message_key=MessageKeys.Auth.CAPTCHA_SENT_FAILED)

    response_data = CaptchaResponse(
        email=captcha_request.email,
        expire_in=CaptchaConstants.EXPIRATION_SECONDS
    )

    return APIResponse.success(
        message_key=MessageKeys.Auth.CAPTCHA_SENT_SUCCESS,
        data=response_data)


@router.get(
    path="/supported-metadata", 
    summary="获取支持的元数据", 
    description="获取支持的元数据",
    response_model=APIResponse[SupportedMetadataResp]
)
@api_handler
async def get_supported_metadata() -> APIResponse[SupportedMetadataResp]:
    """ 获取支持的元数据 """
    catalog_service = CatalogService()
    meta_data = await catalog_service.get_supported_metadata()
    return APIResponse.success(message_key=MessageKeys.Common.SUPPORTED_METADATA_SUCCESS, data=meta_data)