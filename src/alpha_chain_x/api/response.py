# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import Response, status
from pydantic import BaseModel
from typing import Generic, TypeVar, Optional
from alpha_chain_x.infrastructure.i18n.language import gettext
from alpha_chain_x.core.request_context import RequestContext

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """API统一响应格式"""
    code: int = 200
    message: str = "success"
    data: Optional[T] = None
    lang: str = "zh_CN"

    @classmethod
    def _build_response(
        cls,
        code: int,
        message_key: Optional[str] = None,
        data: Optional[T] = None
    ) -> "APIResponse[T]":
        """构建响应的内部方法"""
        lang = RequestContext.get_current_language()
        message = gettext(key=message_key, lang=lang) if message_key else "success"
        return cls(code=code, message=message, data=data, lang=lang)

    @classmethod
    def success(
        cls,
        message_key: Optional[str] = None,
        data: Optional[T] = None
    ) -> "APIResponse[T]":
        """成功响应"""
        return cls._build_response(code=0, message_key=message_key, data=data)

    @classmethod
    def error(
        cls,
        message_key: Optional[str] = None,
        code: int = 1,
        data: Optional[T] = None
    ) -> "APIResponse[T]":
        """错误响应"""
        return cls._build_response(code=code, message_key=message_key, data=data)

    @classmethod
    def validation_error(
        cls,
        message_key: Optional[str] = None,
        data: Optional[T] = None
    ) -> "APIResponse[T]":
        """参数验证错误响应"""
        return cls._build_response(
            code=status.HTTP_400_BAD_REQUEST,
            message_key=message_key,
            data=data
        )

    @classmethod
    def server_error(
        cls,
        message_key: Optional[str] = None,
        data: Optional[T] = None
    ) -> "APIResponse[T]":
        """服务器内部错误响应"""
        return cls._build_response(
            code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message_key=message_key,
            data=data
        )
