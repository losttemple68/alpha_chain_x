# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from .base.base_sql_model import BaseSQLModel


class StrategyModel(BaseSQLModel):
    __tablename__ = "strategy_model"

    code: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False, comment='策略代码')
    label: Mapped[str] = mapped_column(String(255), nullable=False, comment='策略名称')
    description: Mapped[str] = mapped_column(String(512), nullable=False, comment='详细描述/备注')
    params_schema: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment='前端表单渲染配置')