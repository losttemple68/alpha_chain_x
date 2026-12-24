# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import EmailStr, BaseModel

class CaptchaRequest(BaseModel):
    """ 验证码请求 """
    email: EmailStr
    captcha_type: str