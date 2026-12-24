# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import EmailStr, BaseModel


class RegisterRequest(BaseModel):
    """用户创建模型"""
    email: EmailStr
    password: str
    captcha: str
    invite_code: str



class LoginRequest(BaseModel):
    """用户登录模型"""
    email: EmailStr
    password: str


class ResetPasswordRequest(BaseModel):
    """重置密码模型"""
    email: EmailStr
    captcha: str
    password: str