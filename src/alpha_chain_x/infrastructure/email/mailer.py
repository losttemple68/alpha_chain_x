# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from pydantic import EmailStr
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig, MessageType
from alpha_chain_x.config.settings import settings
from alpha_chain_x.core.constants import CaptchaConstants
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.common import CaptchaType


_fastmail: Optional[FastMail] = None


def _get_fastmail() -> Optional[FastMail]:
    global _fastmail
    if _fastmail is not None:
        return _fastmail

    # 关键邮箱配置任意一项为空，直接返回 None，不构造 ConnectionConfig
    if not settings.EMAIL_USERNAME or not settings.EMAIL_PASSWORD or not settings.EMAIL_FROM:
        logger.warning("Email configuration is incomplete, email function disabled")
        return None

    mail_conf = ConnectionConfig(
        MAIL_USERNAME=str(settings.EMAIL_USERNAME),
        MAIL_PASSWORD=settings.EMAIL_PASSWORD.get_secret_value(),
        MAIL_FROM=str(settings.EMAIL_FROM),
        MAIL_PORT=settings.EMAIL_PORT,
        MAIL_SERVER=settings.EMAIL_SERVER,
        MAIL_STARTTLS=settings.EMAIL_STARTTLS,
        MAIL_SSL_TLS=settings.EMAIL_SSL_TLS,
        USE_CREDENTIALS=settings.EMAIL_USE_CREDENTIALS,
        VALIDATE_CERTS=settings.EMAIL_VALIDATE_CERTS,
    )
    _fastmail = FastMail(mail_conf)
    return _fastmail


async def send_verification_email(email: EmailStr, code: str, captcha_type: str = "verification") -> bool:
    """发送验证码邮件"""
    fm = _get_fastmail()
    if fm is None:
        logger.warning(f"邮件服务未配置，跳过发送邮件至 {email}")
        return False

    try:
        if captcha_type == CaptchaType.REGISTER:
            subject = "欢迎注册 - 验证码"
            body = f"您的注册验证码是：{code}, {CaptchaConstants.EXPIRATION_SECONDS//60}分钟内有效"
        else:
            # 如果你还有其他类型（重置密码等）可以在这里扩展
            subject = "验证码"
            body = f"您的验证码是：{code}, {CaptchaConstants.EXPIRATION_SECONDS//60}分钟内有效"

        message = MessageSchema(
            subject=subject,
            recipients=[email],
            body=body,
            subtype=MessageType.plain,
        )

        await fm.send_message(message)
        logger.info(f"验证码邮件已发送至: {email}")
        return True
    except Exception as e:
        logger.exception(f'发送邮件失败: {str(e)}')
        return False
