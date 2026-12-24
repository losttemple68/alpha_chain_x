# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import BigInteger, Integer, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.enums.common import DelFlag
from .base.base_sql_model import BaseSQLModel


class UserApiKeys(BaseSQLModel):
    """API密钥"""
    __tablename__ = "user_api_keys"

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID")
    exchange: Mapped[str] = mapped_column(String(36), nullable=False, comment='交易所名称:BINANCE, BITGET, COINBASE')
    name: Mapped[str] = mapped_column(String(255), nullable=True, comment="密钥别名，用于区分同一用户多条API")
    api_key: Mapped[str] = mapped_column(String(255), nullable=False, comment="API密钥")
    api_secret_encrypted: Mapped[str] = mapped_column(String(500), nullable=False, comment="API密钥")
    passphrase_encrypted: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="交易密码")
    expires_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True, comment="过期时间")

    del_flag: Mapped[int] = mapped_column(Integer, default=DelFlag.NORMAL.value, index=True, comment="软删除标记：1正常，0已删除")