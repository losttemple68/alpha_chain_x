# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from sqlalchemy import DECIMAL, JSON, Integer, String, BigInteger
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.enums.common import DelFlag
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from .base_sql_model import BaseSQLModel


class StrategyBaseInfo(BaseSQLModel):
    __abstract__ = True

    # 公共字段：配置 + 实例都需要
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID")
    api_id: Mapped[int] = mapped_column(Integer, nullable=False, comment='API ID, 关联api_keys_id')
    exchange: Mapped[str] = mapped_column(String(32), nullable=False, comment='交易所名称:BINANCE, BITGET, COINBASE')

    symbol: Mapped[str] = mapped_column(String(32), index=True, comment="交易对")
    position_side: Mapped[PositionSide] = mapped_column(String(32), nullable=False, comment='持仓方向')
    product_type: Mapped[str] = mapped_column(String(32), comment="产品类型")
    leverage: Mapped[int] = mapped_column(Integer, comment="杠杆倍数")
    initial_capital: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="策略初始资金")
    max_hold_orders: Mapped[int] = mapped_column(Integer, default=0, comment="最大持仓单数")

    code: Mapped[str] = mapped_column(String(64), nullable=False, comment='关联策略模板code')
    params: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment='参数结构')

    del_flag: Mapped[int] = mapped_column(Integer, default=DelFlag.NORMAL.value, index=True, comment="软删除标记：1正常，0已删除")