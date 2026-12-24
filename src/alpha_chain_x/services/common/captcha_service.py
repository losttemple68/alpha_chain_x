# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import string
import random
from pydantic import EmailStr

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.request.common_request import CaptchaRequest
from alpha_chain_x.core.constants import CaptchaConstants
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.infrastructure.email.mailer import send_verification_email
from alpha_chain_x.config.settings import settings


class CaptchaService:
    """验证码服务类"""

    async def send_captcha(self, request: CaptchaRequest) -> bool:
        # 生成验证码
        try:
            code = await self.generate_verification_code(
                email=request.email,
                captcha_type=request.captcha_type
            )
            logger.debug(f"验证码:{code}")
            if settings.DEBUG_MODE:
                return True

            # 调用邮件服务
            success = await send_verification_email(
                email=request.email,
                code=code,
                captcha_type=request.captcha_type
            )

            return success
        except Exception as e:
            logger.exception(str(e))
            return False

    async def generate_verification_code(self, email: EmailStr, captcha_type: str) -> str:
        """生成验证码"""
        try:
            code = "".join(random.choices(string.digits, k=CaptchaConstants.DEFAULT_DIGITS))
            key = RedisKeyPatterns.CAPTCHA_KEY.format(
                captcha_type=captcha_type,
                email=email
            )
            redis_client = await get_redis_client()
            logger.debug(f"生成验证码: {code}, key:{key}")
            await redis_client.set(key, code, ex=CaptchaConstants.EXPIRATION_SECONDS)
            return code
        except Exception as e:
            logger.exception(f"生成验证码失败: {str(e)}")
            raise e