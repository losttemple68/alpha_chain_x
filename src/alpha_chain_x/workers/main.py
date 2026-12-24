# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import os
from alpha_chain_x.db.database.session import init_database, close_database
from starlette.middleware.cors import CORSMiddleware
from fastapi import FastAPI
from fastapi.routing import APIRoute
from contextlib import asynccontextmanager
from alpha_chain_x.config.settings import settings
from alpha_chain_x.api.main import api_router
from alpha_chain_x.infrastructure.logging.logger_factory import close_all_logger, logger, start_all_loggers
from alpha_chain_x.api.middleware.context import ContextMiddleware
from alpha_chain_x.services.strategy.manager.engine import get_strategy_engine
from alpha_chain_x.workers.init_market import init_strategy_model

def custom_generate_unique_id(route: APIRoute) -> str:
    if not route.tags:
        return route.name

    return f"{route.tags[0]}-{route.name}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    try:
        print(f"进程ID: {os.getpid()}")
        
        # 1. 初始化数据库
        await init_database()

        await start_all_loggers()

        await init_strategy_model()
        # 3.恢复策略
        engine = await get_strategy_engine()
        await engine.initialize()
        
        # # 2. 打印所有路由
        # print("=== 已注册的路由 ===")
        # for route in app.routes:
        #     if hasattr(route, "path"):
        #         route_type = "WebSocket" if hasattr(route, "endpoint") and "websocket" in str(route.endpoint).lower() else "HTTP"
        #         print(f"  {route_type}: {route.path}")
        
        # # 3. 特别检查 WebSocket 路由
        # ws_routes = []
        # for route in app.routes:
        #     if hasattr(route, "path") and hasattr(route, "endpoint"):
        #         endpoint_str = str(route.endpoint).lower()
        #         if "websocket" in endpoint_str:
        #             ws_routes.append(route.path)
        
        # print(f"找到 {len(ws_routes)} 个 WebSocket 路由: {ws_routes}")
        # print("==================================================================")
        
        # 应用启动完成
        logger.info(f"✅ 应用启动完成,  pid={os.getpid()}")

        yield
        
    except Exception as e:
        import sys
        print(f"❌ 启动错误: {e}", file=sys.stderr)
        raise
    
    finally:
        # 关闭阶段
        print("🛑 应用关闭中...")
        try:
            # 关闭日志
            await close_all_logger()
            # 关闭数据库
            await close_database()
        except Exception as e:
            print(f"❌ 关闭错误: {e}")


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
    lifespan=lifespan
)
      

if settings.all_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5544",
            "http://127.0.0.1:5544",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.add_middleware(ContextMiddleware)

app.include_router(router=api_router, prefix=settings.API_V1_STR)
