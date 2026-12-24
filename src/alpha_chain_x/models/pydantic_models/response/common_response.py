# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import EmailStr, BaseModel
from alpha_chain_x.models.enums.exchange_enum import Exchange, Symbol

class CaptchaResponse(BaseModel):
    email: EmailStr
    expire_in: int


class SupportedMetadataResp(BaseModel):
    exchanges: list[Exchange]
    symbols: list[Symbol]