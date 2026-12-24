# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from alpha_chain_x.db.database.query.base_query import async_find_by_fields
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.exchange_enum import Exchange, PositionSide, ProductType
from alpha_chain_x.models.enums.grid_enums import OrderSnapRemark
from alpha_chain_x.models.enums.order_enum import OrderOperateType
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.strategy.order_snap_internal import CreateOrderSnapReq
from alpha_chain_x.models.pydantic_models.internal.strategy.snap_meta import AnyOrderSnapContent
from alpha_chain_x.models.pydantic_models.request.strategy.order_snap_request import OrderSnap
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import StrategyPositionGroupBase
from alpha_chain_x.models.pydantic_models.response.strategy.order_snap_response import OrderSnapItem
from alpha_chain_x.models.sql_models.order_snap import OrderSnaps
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class OrderSnapRepo:
    orm_table = OrderSnaps
    out_dto = OrderSnapItem

    @staticmethod
    def _orm_to_dto(orm: OrderSnaps) -> Optional[OrderSnapItem]:
        """ORM转DTO，增加解析容错"""
        try:
            position_list = StrategyPositionGroupBase(**orm.position_list)
            snap_content = AnyOrderSnapContent(**orm.snapshot_json)
            indicators = SymbolIndicators(**orm.facter_json)

            data = dict(
                user_id=orm.user_id,
                strategy_id=orm.strategy_id,
                client_order_id=orm.client_order_id,
                operate_type=OrderOperateType(orm.operate_type),
                exchange=Exchange(orm.exchange),
                current_price=orm.current_price,
                current_indicators=indicators,
                symbol=orm.symbol,
                product_type=ProductType(orm.product_type),
                position_side=PositionSide(orm.position_side),
                position_list=position_list,
                remark=orm.remark,
                snap_content=snap_content,
            )
            if orm.snap_remark:
                data["snap_remark"] = OrderSnapRemark(orm.snap_remark)
            return OrderSnapItem(**data)
        except Exception as e:
            logger.exception(e)
            return None

    @classmethod
    async def create(
        cls,
        req: CreateOrderSnapReq
    ) -> bool:
        try:
            async with get_async_session() as session:
                entity = OrderSnaps(
                    user_id=req.user_id,
                    strategy_id=req.strategy_id,
                    client_order_id=req.client_order_id,
                    operate_type=req.operate_type.value,
                    exchange=req.exchange.value,
                    current_price=req.current_price,
                    symbol=req.symbol,
                    product_type=req.product_type.value,
                    position_side=req.position_side.value,
                    position_list=req.position_list.model_dump(mode="json"),
                    snap_remark=req.snap_remark.value if req.snap_remark is not None else None,
                    remark=req.remark.strip(),
                    snapshot_json=req.snap_content.model_dump(mode="json"),
                    facter_json=req.current_indicators.model_dump(mode="json"),
                )
                session.add(entity)
                await session.commit()
            return True
        except Exception as e:
            logger.exception(f"创建OrderSnap快照异常, req:{req} {e}")
            return False

    @classmethod
    async def get_unique_snap(
        cls,
        order_snap: OrderSnap,
        user_id: int
    ) -> Optional[OrderSnapItem]:
        async with get_async_session() as session:
            result = await async_find_by_fields(
                model_class=cls.orm_table,
                client_order_id=order_snap.client_order_id,
                operate_type=order_snap.operate_type,
                user_id=user_id,
                session=session,
                return_list=False
            )
            if not result:
                return None
            return cls._orm_to_dto(result)
