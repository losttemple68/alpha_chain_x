# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
import json
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_DOWN, Decimal
from typing import TYPE_CHECKING, Optional, Tuple
from alpha_chain_x.models.enums.common import RedisDB

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.exchange_enum import PositionMode
from alpha_chain_x.models.pydantic_models.internal.exchange.market import (
    ExchangeAccountConfig,
    ExchangeSymbolInfo,
    UniversalFundingRate,
)
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.services.external.exchange.service.exchange_account_service import ExchangeAccountService


class MarketService:
    def __init__(self, strategy: BaseTradingStrategy):
        self.strategy = strategy
        self.logger = strategy.logger
        self.redis_client = None
        # 交易基础配置
        self.position_mode: Optional[PositionMode] = None  # 持仓模式 (单向/双向)
        self.symbol_info: Optional[ExchangeSymbolInfo] = None

    async def initialize(self):
        self.redis_client = await get_redis_client(RedisDB.MARKET)
        await self._init_exchange_config()

    def calc_min_order_notional(self, mark_price: Decimal) -> Decimal:
        """计算当前行情下，交易所要求的最小订单名义价值"""
        if self.symbol_info is None:
            self.logger.error("交易所交易对元数据symbol_info未初始化")
            return DECIMAL_ZERO

        if mark_price <= DECIMAL_ZERO:
            fallback = self.symbol_info.min_notional
            self.logger.warning(
                f"标记价格非法 mark_price={mark_price}, 使用保底最小名义价值={fallback}"
            )
            return fallback

        qty_based = self.symbol_info.min_qty * mark_price
        effective_min = max(self.symbol_info.min_notional, qty_based)
        self.logger.debug(
            f"最小下单金额计算 | 静态基准={self.symbol_info.min_notional}, "
            f"最小数量金额={qty_based}, 生效阈值={effective_min}"
        )
        return effective_min

    def align_order_quantity(self, raw_qty: Decimal, ceil_mode: bool = True) -> Decimal:
        """
        将原始下单数量对齐至交易所stepSize
        :param raw_qty: 计算得出的原始仓位数量，>=0
        :param ceil_mode: True=向上取整(ROUND_CEILING)，False=向下截断(ROUND_FLOOR)
        :return: 符合step步进的合法数量；raw_qty<=0返回DECIMAL_ZERO
        """
        if self.symbol_info is None:
            self.logger.error("align_order_quantity: symbol_info未初始化")
            return DECIMAL_ZERO

        step = self.symbol_info.step_size
        min_qty = self.symbol_info.min_qty

        if raw_qty <= DECIMAL_ZERO:
            return DECIMAL_ZERO

        rounding = ROUND_CEILING if ceil_mode else ROUND_FLOOR
        aligned = (raw_qty / step).to_integral_value(rounding=rounding) * step

        if aligned < min_qty:
            self.logger.warning(
                f"对齐后小于min_qty，强制提升至min_qty, raw={raw_qty}, aligned={aligned}, min_qty={min_qty}, ceil_mode={ceil_mode}"
            )
            aligned = min_qty

        return aligned

    def check_order_quantity(self, raw_qty: Decimal) -> Tuple[bool, Decimal, str]:
        """
        完整校验下单数量（LOT_SIZE全部规则）
        :param raw_qty: 原始待下单数量
        :return: (是否合法, 对齐后合法数量, 错误信息)
        """
        # 1. 校验元数据是否加载
        if self.symbol_info is None:
            msg = "交易对交易所元数据未初始化，无法校验数量"
            self.logger.error(msg)
            return False, DECIMAL_ZERO, msg

        info = self.symbol_info
        aligned_qty = self.align_order_quantity(raw_qty)

        # 2. 校验不能小于0
        if aligned_qty <= DECIMAL_ZERO:
            msg = f"下单数量不能小于等于0，原始={raw_qty},对齐后={aligned_qty}"
            self.logger.warning(msg)
            return False, aligned_qty, msg

        # 3. 校验大于等于最小下单量 minQty
        if aligned_qty < info.min_qty:
            msg = f"下单数量低于最小限制min_qty={info.min_qty}, 当前对齐数量={aligned_qty}"
            self.logger.warning(msg)
            return False, aligned_qty, msg

        # 4. 校验小于等于最大下单量 maxQty
        if aligned_qty > info.max_qty:
            msg = f"下单数量超出最大限制max_qty={info.max_qty}, 当前对齐数量={aligned_qty}"
            self.logger.warning(msg)
            return False, aligned_qty, msg

        # 全部校验通过
        return True, aligned_qty, ""

    def align_order_price(self, raw_price: Decimal) -> Decimal:
        """价格对齐tick_size，适配交易所价格精度"""
        if self.symbol_info is None:
            self.logger.error("align_order_price: symbol_info未初始化")
            return DECIMAL_ZERO

        tick = self.symbol_info.tick_size
        aligned = (raw_price / tick).to_integral_value(rounding=ROUND_HALF_DOWN) * tick
        return aligned

    def check_order_price(self, raw_price: Decimal) -> tuple[bool, Decimal, str]:
        """完整校验挂单价格区间+精度"""
        if self.symbol_info is None:
            msg = "交易对元数据未初始化，无法校验价格"
            self.logger.error(msg)
            return False, DECIMAL_ZERO, msg

        info = self.symbol_info
        aligned_p = self.align_order_price(raw_price)

        if aligned_p <= DECIMAL_ZERO:
            msg = f"挂单价格不能小于等于0，原始={raw_price},对齐后={aligned_p}"
            self.logger.warning(msg)
            return False, aligned_p, msg

        if aligned_p < info.min_price:
            msg = f"价格低于最小限制 min_price={info.min_price}, 当前={aligned_p}"
            self.logger.warning(msg)
            return False, aligned_p, msg

        if aligned_p > info.max_price:
            msg = f"价格超出最大限制 max_price={info.max_price}, 当前={aligned_p}"
            self.logger.warning(msg)
            return False, aligned_p, msg

        return True, aligned_p, ""

    async def get_current_market_price(self) -> Decimal:
        try:
            if not self.redis_client:
                self.logger.print_full_stack()
                self.logger.warning("redis_client is null")
                return DECIMAL_ZERO

            redis_key = RedisKeyPatterns.QUOTE_DATA.format(
                exchange=self.strategy.exchange.value,
                product_type=self.strategy.product_type.value,
                symbol=self.strategy.symbol.value,
            )

            data = await self.redis_client.get(redis_key)
            if not data:
                return DECIMAL_ZERO

            data = json.loads(data)
            last_price = data.get("last_price")
            return Decimal(str(last_price))
        except Exception as e:
            self.logger.exception(str(e))
            return DECIMAL_ZERO

    async def _init_exchange_config(self):
        """初始化交易所精度、持仓模式等配置"""
        try:
            # 提取账户信息（语义更清晰）
            if not self.strategy.api_info:
                return

            api_key = self.strategy.api_info.api_key
            api_secret_encrypted = self.strategy.api_info.api_secret_encrypted
            exchange = self.strategy.api_info.exchange
            passphrase = self.strategy.api_info.passphrase_encrypted

            # 构建配置
            config = ExchangeAccountConfig(
                api_key=str(api_key),
                api_secret_encrypted=str(api_secret_encrypted),
                exchange=exchange,
                passphrase_encrypted=str(passphrase),
            )

            # 初始化服务
            account_service = ExchangeAccountService(config)

            # 获取持仓模式
            self.position_mode = await account_service.get_position_side_mode(self.strategy.product_type)
            self.logger.debug(f"持仓模式初始化完成: {self.position_mode}")

            # 获取交易所信息
            self.symbol_info = await account_service.get_exchange_info(self.strategy.symbol, self.strategy.product_type)
            if not self.symbol_info:
                self.logger.error("获取交易所信息失败")
                return

            self.logger.debug(f"交易所信息初始化完成: {self.symbol_info}")
        except Exception as e:
            self.logger.exception(f"初始化交易所配置失败: {e}")

    async def get_fee_rate(self) -> Decimal:
        """获取当期资金费率"""
        redis_key = RedisKeyPatterns.MARKET_DATA["FRE_RATE"].format(
            exchange=self.strategy.exchange.value,
            product_type=self.strategy.product_type.value,
            symbol=self.strategy.symbol.value,
        )
        if not self.redis_client:
            return DECIMAL_ZERO

        json_str = await self.redis_client.get(redis_key)
        if not json_str:
            return DECIMAL_ZERO

        try:
            funding_data = UniversalFundingRate.model_validate_json(json_str)
            if funding_data.funding_rate is None:
                return DECIMAL_ZERO

            return Decimal(str(funding_data.funding_rate))
        except Exception:
            return DECIMAL_ZERO
