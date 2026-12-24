# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import uuid
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyInstanceParams
from .base.strategy_base_info import StrategyBaseInfo


def generate_config_id():
    return f"strategy_cfg_{uuid.uuid4()}"


class StrategyConfig(StrategyBaseInfo):
    __tablename__ = "strategy_config"

    config_id: Mapped[str] = mapped_column(String(64), default=generate_config_id, 
                                           nullable=False, unique=True, comment="配置唯一ID")

    config_name: Mapped[str] = mapped_column(String(32), nullable=False, comment='配置名称')


    def to_strategy_instance_params(self) -> StrategyInstanceParams:
        fields = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        
        return StrategyInstanceParams(
            **fields,
        )