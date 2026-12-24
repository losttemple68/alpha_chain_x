# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from .base.profit_base import ProfitBase


class ApiProfitDaily(ProfitBase):
    __tablename__ = "api_profit_daily"
    __table_args__ = (
        Index("ix_api_date", "api_id", "product_type", "date", unique=True),
    )

    api_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_type: Mapped[str] = mapped_column(String(32), nullable=False)
