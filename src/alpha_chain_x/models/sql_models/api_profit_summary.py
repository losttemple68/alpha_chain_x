# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import Index, String, Integer
from sqlalchemy.orm import Mapped, mapped_column
from .base.profit_base import ProfitBase


class ApiProfitSummary(ProfitBase):
    __tablename__ = "api_profit_summary"
    __table_args__ = (
        Index("ix_api_product", "api_id", "product_type", unique=True),
    )

    api_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_type: Mapped[str] = mapped_column(String(16), nullable=False)