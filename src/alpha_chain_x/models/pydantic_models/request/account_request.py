# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from pydantic import BaseModel, EmailStr
from alpha_chain_x.models.enums.exchange_enum import Exchange


class BindApiKeysRequest(BaseModel):
    # 显式定义相同字段，保持解耦
    exchange: Exchange
    api_key: str
    api_secret: str
    name: Optional[str] = None
    passphrase: Optional[str] = None


class UnbindApiKeysRequest(BaseModel):
    api_id: int


class ApiKeyUpdateNameRequest(BaseModel):
    name: str