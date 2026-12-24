# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from starlette.types import ASGIApp, Scope, Receive, Send
from starlette.requests import Request
from alpha_chain_x.core.request_context import RequestContext
from alpha_chain_x.infrastructure.i18n.language import get_current_language
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class ContextMiddleware:
    """上下文中间件 - 兼容 WebSocket"""
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # 判断请求类型
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return

        if scope["type"] == "websocket":
            await self._handle_websocket(scope, receive, send)
        else:
            await self._handle_http(scope, receive, send)

    async def _handle_websocket(self, scope: Scope, receive: Receive, send: Send):
        """处理 WebSocket 请求"""
        # 从查询参数获取语言
        query_string = scope.get("query_string", b"").decode()
        query_params = {}
        if query_string:
            for param in query_string.split("&"):
                if "=" in param:
                    key, value = param.split("=", 1)
                    query_params[key] = value

        lang = query_params.get("lang", "")
        final_lang = get_current_language(ws_lang=lang)

        with RequestContext(request=None, lang=final_lang):
            logger.info(f"WebSocket 连接: {scope.get('path')}")
            await self.app(scope, receive, send)

    async def _handle_http(self, scope: Scope, receive: Receive, send: Send):
        """处理 HTTP 请求"""
        request = Request(scope, receive)
        lang = get_current_language(request)

        with RequestContext(request=request, lang=lang):
            # 处理请求
            response = await self.app(scope, receive, send)
            return response
