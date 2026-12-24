# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.models.enums.exchange_enum import Exchange, Symbol
from alpha_chain_x.models.pydantic_models.response.common_response import SupportedMetadataResp
from alpha_chain_x.infrastructure.logging.logger_factory import logger

class CatalogService:

    async def get_supported_metadata(self) -> SupportedMetadataResp:
        try:
            exchnages: list[Exchange] = [e.value for e in Exchange]
            symbols: list[Symbol] = [s.value for s in Symbol]
            return SupportedMetadataResp(exchanges=exchnages, symbols=symbols)
        except Exception as e:
            logger.exception(f"获取支持的元数据失败:{e}")
            raise e