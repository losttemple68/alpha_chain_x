# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Dict, Optional

from pydantic import ValidationError

from alpha_chain_x.models.pydantic_models.internal.exchange.market import (
    AccountBalanceDTO,
    AssetBalanceDTO,
    ExchangeSymbolInfo,
)
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.number_utils import get_decimal_precision
from alpha_chain_x.services.external.exchange.data_adapters.base.transformer_protocols import (
    AccountTransformProtocol,
    ExchangeInfoTransformProtocol,
)


class BinanceSpotTransformer(AccountTransformProtocol, ExchangeInfoTransformProtocol):
    """现货转换器：只实现自己需要的协议，不碰资金费率、持仓模式、kline、fee"""

    @classmethod
    def transform_account(cls, raw: Optional[Dict]) -> Optional[AccountBalanceDTO]:
        try:
            if not raw:
                return None
            balances = raw.get("balances", [])
            assets = []
            total_available = Decimal(0)
            total_locked = Decimal(0)
            for item in balances:
                asset = item.get("asset")
                free = Decimal(item.get("free", "0"))
                if free > 0:
                    assets.append(AssetBalanceDTO(symbol=asset, available=free))
                    total_available += free
            return AccountBalanceDTO(available=total_available, locked=total_locked, assets=assets)
        except Exception as e:
            logger.exception(str(e))
            return None

    @classmethod
    def transform_exchange_info(cls, data: Optional[Dict], target_symbol: str) -> Optional[ExchangeSymbolInfo]:
        try:
            if not data:
                logger.info("spot exchange info is empty")
                return None
            symbols_from_exchange = data.get("symbols", [])
            if not symbols_from_exchange:
                logger.info("spot exchange info no symbols list")
                return None
            target_item: Optional[Dict] = None
            for item in symbols_from_exchange:
                if item.get("symbol") == target_symbol:
                    target_item = item
                    break
            if not target_item:
                logger.warning(f"spot: symbol {target_symbol} not found")
                return None
            if target_item.get("status") != "TRADING":
                logger.warning(f"spot symbol:{target_symbol} status not TRADING")
                return None

            filters = target_item.get("filters", [])
            price_filter: Optional[Dict] = None
            lot_size_filter: Optional[Dict] = None
            notional_filter: Optional[Dict] = None
            for f in filters:
                ft = f.get("filterType")
                if ft == "PRICE_FILTER":
                    price_filter = f
                elif ft == "LOT_SIZE":
                    lot_size_filter = f
                elif ft == "NOTIONAL":
                    notional_filter = f
            if not (price_filter and lot_size_filter and notional_filter):
                logger.warning(
                    f"spot symbol:[{target_symbol}] missing required filter. "
                    f"price={price_filter is not None}, lot={lot_size_filter is not None}, notional={notional_filter is not None}"
                )
                return None

            min_notional_str = notional_filter.get("minNotional")
            if min_notional_str is None:
                logger.warning(f"spot symbol:[{target_symbol}] NOTIONAL filter missing minNotional")
                return None

            tick_size = Decimal(price_filter["tickSize"])
            step_size = Decimal(lot_size_filter["stepSize"])
            price_precision = get_decimal_precision(tick_size)
            quantity_precision = get_decimal_precision(step_size)

            model_data = {
                "symbol": target_symbol,
                "price_precision": price_precision,
                "quantity_precision": quantity_precision,
                "tick_size": tick_size,
                "min_price": Decimal(price_filter["minPrice"]),
                "max_price": Decimal(price_filter["maxPrice"]),
                "step_size": step_size,
                "min_qty": Decimal(lot_size_filter["minQty"]),
                "max_qty": Decimal(lot_size_filter["maxQty"]),
                "min_notional": Decimal(min_notional_str),
            }
            return ExchangeSymbolInfo(**model_data)
        except ValidationError as ve:
            logger.warning(f"spot symbol:[{target_symbol}] build ExchangeSymbolInfo validate failed, err={ve}")
            return None
        except Exception as e:
            logger.exception(f"spot transform_exchange_info error: {str(e)}")
            return None
