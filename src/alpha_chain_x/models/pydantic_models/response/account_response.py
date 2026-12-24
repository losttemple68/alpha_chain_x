# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from pydantic import BaseModel, Field
from datetime import datetime

from alpha_chain_x.models.pydantic_models.internal.exchange.market import AccountBalanceDTO


class ApiKeyItem(BaseModel):
    id: int
    exchange: str
    api_key: str
    created_at: datetime
    name: Optional[str] = None


class ApiKeysResponse(BaseModel):
    api_keys: list[ApiKeyItem]


class BindApiKeyResponse(BaseModel):
    """
    绑定API密钥响应结构体
    """
    id: int = Field(..., description="API密钥绑定记录ID")


class UserAssetResponse(BaseModel):
    api_id: int = Field(..., description="API密钥ID")
    account_info: AccountBalanceDTO = Field(..., description="账户余额信息")
