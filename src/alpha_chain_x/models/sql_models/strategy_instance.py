# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from sqlalchemy import String, DECIMAL, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from .base.strategy_base_info import StrategyBaseInfo
from alpha_chain_x.models.enums.meta import StrategyInstanceStatus


class StrategyInstance(StrategyBaseInfo):
    __tablename__ = "strategy_instance"

    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False, comment='实例唯一ID, 对外暴露')
    config_id: Mapped[str] = mapped_column(String(64), nullable=False, comment='配置ID, 策略配置ID')
    instance_name: Mapped[str] = mapped_column(String(64), nullable=False, comment='实例名称')
    status: Mapped[StrategyInstanceStatus] = mapped_column(String(32), nullable=False)
    available_balance: Mapped[Decimal] = mapped_column(
        DECIMAL(24, 8), nullable=False, default=0,
        comment="【可用余额】后续充值、追加、下单、平仓都用这个字段"
    )

    profit: Mapped[Decimal | None] = mapped_column(DECIMAL(24,8), nullable=True, default=0.0, comment='已实现利润')
    start_time: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True, comment="启动时间")


    def to_strategy_running_params(self) -> StrategyRunningParams:
        fields = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        
        return StrategyRunningParams(
            **fields,
        )