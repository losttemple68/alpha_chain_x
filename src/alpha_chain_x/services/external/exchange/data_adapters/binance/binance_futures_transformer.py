# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from alpha_chain_x.models.enums.exchange_enum import PositionMode
from alpha_chain_x.models.pydantic_models.internal.exchange.market import (
    AccountBalanceDTO,
    AssetBalanceDTO,
    ExchangeSymbolInfo,
    FeeRate,
    FundingRateItem,
    Kline,
    FundingRateHistory,
    UniversalFundingRate,
)
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.external.exchange.data_adapters.base.transformer_protocols import (
    AccountTransformProtocol,
    ExchangeInfoTransformProtocol,
    PositionModeTransformProtocol,
    KlineTransformProtocol,
    FeeRateTransformProtocol,
    FundingRateTransformProtocol,
)


class BinanceFuturesTransformer(
    AccountTransformProtocol,
    ExchangeInfoTransformProtocol,
    PositionModeTransformProtocol,
    KlineTransformProtocol,
    FeeRateTransformProtocol,
    FundingRateTransformProtocol,
):
    """币安合约转换器：实现全部协议能力"""

    @classmethod
    def transform_kline_info(cls, data: Optional[List[List[Any]]]) -> List[Kline]:
        if not data:
            return []
        result = []
        for bar in data:
            try:
                kline = Kline(
                    open_time=bar[0],
                    open=Decimal(bar[1]),
                    high=Decimal(bar[2]),
                    low=Decimal(bar[3]),
                    close=Decimal(bar[4]),
                    volume=Decimal(bar[5]),
                    close_time=bar[6] if len(bar) > 6 else None,
                )
                result.append(kline)
            except (IndexError, ValueError, TypeError):
                continue
        return result

    @classmethod
    def transform_fee_rate(cls, data: Optional[Dict]) -> Optional[FeeRate]:
        if not data:
            return None
        try:
            maker = Decimal(data["makerCommissionRate"])
            taker = Decimal(data["takerCommissionRate"])
        except KeyError as e:
            raise ValueError(f"币安合约费率接口字段缺失: {e}") from e
        return FeeRate(maker=maker, taker=taker)

    @classmethod
    def transform_account(cls, account: Optional[Dict]) -> Optional[AccountBalanceDTO]:
        try:
            if not account:
                return None
            available = Decimal(account.get("availableBalance", 0))
            assets_data = account.get("assets", [])
            assets = []
            for item in assets_data:
                asset = item.get("asset")
                available_balance = Decimal(item.get("availableBalance", 0))
                if available_balance > 0:
                    assets.append(AssetBalanceDTO(symbol=asset, available=available_balance))
            return AccountBalanceDTO(available=available, assets=assets)
        except Exception as e:
            logger.exception(str(e))
            return None

    @classmethod
    def transform_position_side_mode(cls, data: Optional[Dict]) -> Optional[PositionMode]:
        try:
            if not data:
                return None
            dualSidePosition = data.get("dualSidePosition")
            return PositionMode.HEDGE if dualSidePosition is True else PositionMode.ONE_WAY
        except Exception as e:
            logger.exception(str(e))
            return None

    @classmethod
    def transform_exchange_info(cls, data: Optional[Dict], target_symbol: str) -> Optional[ExchangeSymbolInfo]:
        try:
            if not data:
                logger.info("futures exchange info is empty")
                return None
            symbols_from_exchange = data.get("symbols", [])
            if not symbols_from_exchange:
                logger.info("在合约交易所信息中未找到 'symbols' 列表。")
                return None
            target_item: Optional[Dict] = None
            for item in symbols_from_exchange:
                s = item.get("symbol")
                if s == target_symbol:
                    target_item = item
                    break
            if not target_item:
                logger.warning(f"futures transform_exchange_info: 未找到交易对 {target_symbol}")
                return None
            if target_item.get("status") != "TRADING":
                logger.warning(f"futures symbol:{target_symbol} 状态非TRADING，不可交易")
                return None

            filters = target_item.get("filters", [])
            price_filter: Optional[Dict] = None
            lot_size_filter: Optional[Dict] = None
            min_notional_filter: Optional[Dict] = None
            for f in filters:
                ft = f.get("filterType")
                if ft == "PRICE_FILTER":
                    price_filter = f
                elif ft == "LOT_SIZE":
                    lot_size_filter = f
                elif ft == "MIN_NOTIONAL":
                    min_notional_filter = f
            if not (price_filter and lot_size_filter and min_notional_filter):
                logger.warning(f"futures symbol:[{target_symbol}] 缺失必要filter配置")
                return None

            model_data = {
                "symbol": target_symbol,
                "price_precision": target_item.get("pricePrecision"),
                "quantity_precision": target_item.get("quantityPrecision"),
                "tick_size": Decimal(price_filter["tickSize"]),
                "min_price": Decimal(price_filter["minPrice"]),
                "max_price": Decimal(price_filter["maxPrice"]),
                "step_size": Decimal(lot_size_filter["stepSize"]),
                "min_qty": Decimal(lot_size_filter["minQty"]),
                "max_qty": Decimal(lot_size_filter["maxQty"]),
                "min_notional": Decimal(min_notional_filter["notional"]),
            }
            return ExchangeSymbolInfo(**model_data)
        except ValidationError as ve:
            logger.warning(f"futures symbol:[{target_symbol}] 构建ExchangeSymbolInfo校验失败, err={ve}")
            return None
        except Exception as e:
            logger.exception(f"futures transform_exchange_info error: {str(e)}")
            return None

    @classmethod
    def batch_transform_funding_rate(cls, raw_list: list) -> FundingRateHistory:
        """批量转换交易所原始数据 → 标准模型列表"""
        result = FundingRateHistory()
        for item in raw_list:
            try:
                funding_rate = FundingRateItem(
                    symbol=item["symbol"],
                    funding_rate=item["fundingRate"],
                    funding_time=item["fundingTime"]
                )
                result.records.append(funding_rate)
            except Exception as e:
                logger.warning(f"转换资金费率失败 {item.get('symbol')}: {e}")

        return result
    

    @classmethod
    def transform_funding_rate(cls, data: Optional[Dict]) -> Optional[UniversalFundingRate]:
        if not data:
            return None

        try:
            return UniversalFundingRate(
                symbol=data["symbol"],
                mark_price=data.get("markPrice"),
                funding_rate=data.get("lastFundingRate"),
                next_funding_time=data.get("nextFundingTime"),
                update_time=data.get("time"),
            )
        except Exception as e:
            logger.warning(f"转换资金费率失败 {e}")
