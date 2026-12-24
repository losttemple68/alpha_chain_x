# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter
from alpha_chain_x.models.pydantic_models.request.auth_request import (
    RegisterRequest, LoginRequest, ResetPasswordRequest)
from alpha_chain_x.models.pydantic_models.response.auth_response import LoginRepose
from alpha_chain_x.api.response import APIResponse
from alpha_chain_x.api.decorators import api_handler
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.user.auth_service import AuthService
from alpha_chain_x.core.constants import MessageKeys


router = APIRouter(tags=["帐号"])

@router.post(
    path="/auth/register",
    summary="用户注册",
    description="创建新用户账户",
    response_model=APIResponse[None])
@api_handler
async def register(
    user_data: RegisterRequest,
):
    """ 注册用户 """
    auth_service = AuthService()
    if not await auth_service.register_user(user_data=user_data):
        return APIResponse.error(message_key=MessageKeys.Auth.REGISTER_FAILED)

    return APIResponse.success(message_key=MessageKeys.Auth.REGISTER_SUCCESS)


@router.post(
    path="/auth/login",
    summary="用户登录",
    description="用户登录",
    response_model=APIResponse[LoginRepose],
)
@api_handler
async def login_access_token(
    login_data: LoginRequest,
):
    """ 用户登录 """
    auth_service = AuthService()
    result, access_token = await auth_service.login(login_data)
    if not result:
        return APIResponse.error(MessageKeys.Auth.LOGIN_FAILED)

    return APIResponse.success(MessageKeys.Auth.LOGIN_SUCCESS, LoginRepose(access_token=access_token))


@router.post(
    path="/auth/password-rest",
    summary="重置密码",
    description="重置密码",
    response_model=APIResponse[None]
)
@api_handler
async def reset_password(
    reset_password_data: ResetPasswordRequest,
):
    """ 重置密码 """
    auth_service = AuthService()
    if await auth_service.reset_password(reset_password_data):
        return APIResponse.success(MessageKeys.Auth.RESET_PASSWORD_SUCCESS)