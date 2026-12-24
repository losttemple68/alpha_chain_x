# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from contextvars import ContextVar
from typing import Optional
from fastapi import Request

from alpha_chain_x.infrastructure.i18n.language import Language
from alpha_chain_x.infrastructure.logging.logger_factory import logger

_current_request: ContextVar[Optional[Request]] = ContextVar("current_request", default=None)
_current_language: ContextVar[str] = ContextVar("current_language", default=Language.ZH_CN)


class RequestContext:
    """请求上下文管理器"""

    def __init__(self, request: Optional[Request] = None, lang: Optional[str] = None):
        self.request = request
        self.lang = lang
        self._request_token = None
        self._lang_token = None

    def __enter__(self):
        if self.request:
            self._request_token = _current_request.set(self.request)
        if self.lang:
            self._lang_token = _current_language.set(self.lang)

        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._request_token:
            _current_request.reset(self._request_token)
        if self._lang_token:
            _current_language.reset(self._lang_token)

    @classmethod
    def get_current_language(cls) -> str:
        """获取当前语言"""
        return _current_language.get()

    @classmethod
    def get_current_request(cls) -> Optional[Request]:
        """获取当前请求"""
        return _current_request.get()
