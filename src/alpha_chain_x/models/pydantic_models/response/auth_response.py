# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import BaseModel


class LoginRepose(BaseModel):
    """登录响应"""
    access_token: str


