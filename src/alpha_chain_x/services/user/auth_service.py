# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from datetime import datetime
from pydantic import EmailStr
from typing import Optional, Dict, Any
from alpha_chain_x.models.enums.common import CaptchaType
from alpha_chain_x.models.pydantic_models.request.auth_request import (
    RegisterRequest,
    LoginRequest,
    ResetPasswordRequest,
)
from alpha_chain_x.models.sql_models.user import User
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.auth.jwt.jwt_manager import jwt_manager
from alpha_chain_x.config.settings import settings
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.utils.auth.password_handler import password_handler


class AuthService:
    """用户认证服务类"""

    async def register_user(self, user_data: RegisterRequest) -> bool:
        try:
            # 1. 判断邀请码
            if not await self.is_valid_invite_code(user_data.invite_code):
                raise Exception(MessageKeys.Auth.INVALID_INVITE_CODE)

            # 2. 判断验证码（当前注释关闭）
            # if not await self.check_captcha(user_data.captcha, user_data.email, CaptchaType.REGISTER):
            #     raise Exception(MessageKeys.Auth.INVALID_CAPTCHA)

            # 3. 检查邮箱是否已注册
            if await self.get_user_by_email(user_data.email):
                raise Exception(MessageKeys.Auth.USER_ALREADY_EXISTS)

            # 4. 检查密码强度，不满足直接抛异常
            password_handler.is_password_strong(user_data.password)

            # 5. 创建用户
            async with get_async_session() as session:
                user = User(
                    email=user_data.email,
                    hashed_password=password_handler.hash_password(user_data.password),
                )
                session.add(user)

            return True
        except Exception as e:
            logger.exception(str(e))
            raise

    async def login(self, login_data: LoginRequest) -> tuple[bool, str]:
        try:
            async with get_async_session() as session:
                # 1. 检查用户是否存在
                user = await async_find_by_fields(
                    model_class=User,
                    session=session,
                    email=login_data.email,
                )
                if not user:
                    raise Exception(MessageKeys.Auth.USER_NOT_FOUND)

                # 2. 校验密码
                if not password_handler.verify_password(login_data.password, user.hashed_password):
                    raise Exception(MessageKeys.Auth.PASSWORD_ERROR)

                user.last_login_at = datetime.now()  # type: ignore
                await session.refresh(user)
                user_id = user.id

            # 3. 生成 token，sub 要求为字符串
            token = jwt_manager.create_access_token({"sub": str(user_id)})
            return True, token
        except Exception as e:
            logger.exception(str(e))
            raise

    async def reset_password(self, reset_password_data: ResetPasswordRequest) -> bool:
        try:
            async with get_async_session() as session:
                # 1. 检查用户是否存在
                user = await async_find_by_fields(
                    model_class=User,
                    session=session,
                    email=reset_password_data.email,
                )
                if not user:
                    raise Exception(MessageKeys.Auth.USER_NOT_FOUND)

                # 2. 校验验证码
                if not await self.check_captcha(
                    reset_password_data.captcha,
                    reset_password_data.email,
                    CaptchaType.CHANGE_PASSWORD,
                ):
                    raise Exception(MessageKeys.Auth.INVALID_CAPTCHA)

                # 3. 更新密码哈希
                user.hashed_password = password_handler.hash_password(reset_password_data.password)

            return True
        except Exception as e:
            logger.exception(str(e))
            raise

    async def is_valid_invite_code(self, invite_code: str) -> bool:
        return invite_code == settings.SYSTEM_INVITE_CODE

    async def is_has_registered(self, email: EmailStr) -> bool:
        """检查邮箱是否已注册"""
        return await self.get_user_by_email(email) is not None

    async def check_captcha(self, captcha: str, email: EmailStr, captcha_type: str) -> bool:
        """检查验证码"""
        try:
            key = RedisKeyPatterns.CAPTCHA_KEY.format(
                captcha_type=captcha_type,
                email=email,
            )
            redis_client = await get_redis_client()
            stored_captcha = await redis_client.get(key)
            logger.debug(f"检查验证码: {captcha}, key:{key}, stored_captcha: {stored_captcha}")
            return stored_captcha == captcha
        except Exception as e:
            logger.exception(f"检查验证码失败: {str(e)}")
            raise e

    async def get_user_by_email(self, email: EmailStr) -> Optional[Dict[str, Any]]:
        """根据邮箱获取用户"""
        user = await async_find_by_fields(
            model_class=User,
            email=email,
            return_list=False,
        )
        return user
