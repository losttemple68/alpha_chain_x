# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Dict, Any
from alpha_chain_x.models.enums.grid_enums import GridMode
from alpha_chain_x.models.enums.consts import StepType


GRID_PARAMS: List[Dict[str, Any]] = [
    {
        "name": "grid_mode",
        "label": "网格运行模式",
        "options": GridMode.values(),
        "default": GridMode.SINGLE_LONG
    },
    {
        "name": "stop_loss_ratio",
        "label": "总资金最大亏损比例",
        "default": 2.5,
    },
    {
        "name": "step_type",
        "label": "网格步长类型",
        "options": StepType.values(),
        "default": StepType.ATR
    },
    {
        "name": "step_value",
        "label": "网格步长数值（根据步长类型解释)"
    }
]

STRATEGY_FORM_CONFIG = {
    "grid": GRID_PARAMS
}