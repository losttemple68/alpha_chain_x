# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import BigInteger, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from typing import Optional
from datetime import datetime
from alpha_chain_x.db.database.session import Base


class BaseSQLModel(Base):
    """所有数据库模型的基类"""
    __abstract__ = True
    
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, index=True, autoincrement=True, comment="唯一ID")
    created_at: Mapped[DateTime] = mapped_column(DateTime, default=func.now(), comment="创建时间")
    updated_at: Mapped[DateTime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), comment="更新时间")

    def to_dict(self, exclude_fields: Optional[list] = None) -> dict:
        """将模型实例转换为字典
        Args:
            exclude_fields: 要排除的字段列表，如 ['hashed_password']
        """
        if exclude_fields is None:
            exclude_fields = []

        result = {}
        for column in self.__table__.columns:
            if column.name in exclude_fields:
                continue

            value = getattr(self, column.name)
            # 处理 datetime 对象
            if isinstance(value, datetime):
                value = value.isoformat()

            result[column.name] = value

        return result


    def __repr__(self) -> str:
        """默认的字符串表示"""
        return f"<{self.__class__.__name__}(id={self.id})>"