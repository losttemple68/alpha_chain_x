# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from pydantic import BaseModel, Field
from pydantic import BaseModel

from alpha_chain_x.models.enums.exchange_enum import Exchange


class UserApiKeyDTO(BaseModel):
    """
    用户API密钥信息（加密存储）
    """
    user_id: int = Field(..., description="用户ID")
    exchange: Exchange = Field(..., description="交易所名称")
    api_key: str = Field(..., description="API Key（公钥）")
    api_secret_encrypted: str = Field(..., description="API Secret 加密密文")
    passphrase_encrypted: Optional[str] = Field(None, description="交易密码/通行短语 加密密文")

    class Config:
        from_attributes = True

    @classmethod
    def from_orm(cls, obj):
        if obj is None:
            return None
        return cls(
            user_id=obj.user_id,
            exchange=Exchange(obj.exchange),
            api_key=obj.api_key,
            api_secret_encrypted=obj.api_secret_encrypted,
            passphrase_encrypted=obj.passphrase_encrypted,
        )

    @classmethod
    def from_dict(cls, data: dict):
        if not data:
            return None
        return cls(
            user_id=data["user_id"],
            exchange=Exchange(data["exchange"]),
            api_key=data["api_key"],
            api_secret_encrypted=data["api_secret_encrypted"],
            passphrase_encrypted=data.get("passphrase_encrypted"),
        )