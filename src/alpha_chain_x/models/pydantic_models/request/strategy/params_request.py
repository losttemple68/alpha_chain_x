# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Optional
from pydantic import BaseModel
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.grid_enums import GridMode
from alpha_chain_x.models.enums.consts import StepType


# ==================== 网格策略参数（继承公共基类） ====================
class GridParams(BaseModel):
    grid_mode: GridMode
    stop_loss_ratio: Decimal                    # 总资金最大亏损比例
    step_type: StepType
    step_value: Optional[Decimal] = DECIMAL_ZERO          # 步长数值（根据step_type解释）


    class Config:
        from_attributes = True


