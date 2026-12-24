# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from .model_router import router as model_router
from .config_router import router as config_router

from .runtime_router import router as runtime_router
from .history_router import router as history_router


strategy_routers = [
    model_router,
    config_router,
    runtime_router,
    history_router
]