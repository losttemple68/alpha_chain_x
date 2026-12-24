# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from pydantic import Field
from alpha_chain_x.models.enums.consts import RiskLevel
from alpha_chain_x.models.enums.grid_enums import GridMode
from alpha_chain_x.models.pydantic_models.base import BaseSchema


class GridSnapMeta(BaseSchema):
    grid_center_price : Decimal = Field(description="网格中心价格")
    step: Decimal = Field(description="网格步进")
    current_grid_mode: GridMode = Field(description="当前网格模式")
    last_rebuild_ts: int = Field(description="上一次网格重建时间戳")
    is_rebuilding: bool = Field(description="是否正在执行网格重建（重建锁）")
    risk_level: RiskLevel = Field(description="快照时刻风控等级")
    pending_adjust_count: int = Field(description="待重建止盈单队列数量")
    pending_refill_count: int = Field(description="待平仓补挂队列数量")
