# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from fastapi import APIRouter
from alpha_chain_x.api.v1.routes import auth, common, accounts
from alpha_chain_x.api.v1.routes.backtest import backtest_routers
from alpha_chain_x.api.v1.routes.strategy import strategy_routers
from alpha_chain_x.api.v1.routes.admin import admin_routers
from alpha_chain_x.api.v1.routes.profit import profit_routers
from alpha_chain_x.infrastructure.websocket.server.dispatcher import get_ws_dispatch

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(common.router)
api_router.include_router(accounts.router)
for router in strategy_routers:
    api_router.include_router(router)

for router in backtest_routers:
    api_router.include_router(router)

for router in admin_routers:
    api_router.include_router(router)

for router in profit_routers:
    api_router.include_router(router)


def get_ws_router():
    """获取 WebSocket 路由器（懒加载）"""
    ws_dispatch = get_ws_dispatch()  # 获取单例
    return ws_dispatch.router


api_router.include_router(get_ws_router())
