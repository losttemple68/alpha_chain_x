# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import random
import string
from sqlalchemy import Integer, String, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.enums.common import DelFlag
from .base.base_sql_model import BaseSQLModel


def generate_invite_code(length: int = 8) -> str:
    """生成邀请码"""
    characters = string.ascii_uppercase
    return ''.join(random.choice(characters) for _ in range(length))


class User(BaseSQLModel):
    """用户表"""
    __tablename__ = "users"

    nickname: Mapped[str] = mapped_column(String(50), nullable=False, default="", comment="昵称")
    email: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False, comment="邮箱")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False, comment="加密后的密码")
    avatar_url: Mapped[str | None] = mapped_column(String(255), nullable=True, default='', comment='头像')
    introduction: Mapped[str | None] = mapped_column(String(255), nullable=True, default='', comment='个人简介')
    invite_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=generate_invite_code, comment='邀请码')
    inviter_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment='邀请人ID')
    # 用户状态
    user_type: Mapped[int] = mapped_column(Integer, default=0, comment="用户类型 0=普通用户 1=管理员 2=VIP")
    # 时间戳
    last_login_at: Mapped[DateTime | None] = mapped_column(DateTime, nullable=True, comment="最后登录时间")
    del_flag: Mapped[int] = mapped_column(Integer, default=DelFlag.NORMAL.value, index=True, comment="软删除标记：1正常，0已删除")