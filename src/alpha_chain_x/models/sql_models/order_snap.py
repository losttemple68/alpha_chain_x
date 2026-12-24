# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from sqlalchemy import DECIMAL, String, BigInteger, JSON
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.sql_models.base.base_sql_model import BaseSQLModel


class OrderSnaps(BaseSQLModel):
    """下单快照表：发起下单请求瞬间快照，记录下单当时全部上下文"""
    __tablename__ = "order_snaps"

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="用户ID")
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False, comment='策略id')
    client_order_id: Mapped[str | None] = mapped_column(String(128), index=True, comment="客户端订单ID")
    operate_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="操作类型 open/close/cancel")
    exchange: Mapped[str] = mapped_column(String(32), nullable=False, comment="交易所: binance/okx/bitget")
    current_price: Mapped[Decimal] = mapped_column(DECIMAL(20, 8), nullable=False, comment="当前价格")
    facter_json: Mapped[dict] = mapped_column(JSON, nullable=False, comment="下单时完整因子json：K线、ATR、RSI等")
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="交易标的")
    product_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="spot / swap")
    position_side: Mapped[str] = mapped_column(String(10), nullable=False, comment="持仓方向 LONG/SHORT")
    position_list: Mapped[list[dict]] = mapped_column(JSON, nullable=True, default=list, comment="当前持仓列表")
    snap_remark: Mapped[str] = mapped_column(String(32), nullable=True, default="", comment="下单动作标记枚举码")
    remark: Mapped[str] = mapped_column(String(256), nullable=False, default="", comment="中文备注")
    snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=False, comment="下单时完整快照json：订单参数、当时网格中线、步长、持仓、风控参数等")
