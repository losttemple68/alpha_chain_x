# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Optional
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.core.global_message.service import get_global_message_service
from alpha_chain_x.models.enums.common import DEFAULT_PAGE, DEFAULT_PAGE_SIZE
from alpha_chain_x.models.enums.consts import GlobalMessageRequest, GlobalMessageType
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyOperateRequest, StrategyRunningParams
from alpha_chain_x.models.pydantic_models.request.strategy.order_snap_request import OrderSnap
from alpha_chain_x.models.pydantic_models.response.strategy.instance_response import (
    StrategyInstanceListResp,
    StrategyPositionListResp,
    StrategyRiskResp,
    StrategyRunningMetaBase
)
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.response.strategy.log_response import StrategyLogListResp
from alpha_chain_x.models.pydantic_models.response.strategy.order_snap_response import OrderSnapItem
from alpha_chain_x.repository.strategy.instance_repo import StrategyInstanceRepo
from alpha_chain_x.repository.order.order_snap_repo import OrderSnapRepo
from alpha_chain_x.repository.strategy.log_repo import StrategyLogRepo


class StrategyRuntimeService:
    async def operate(self, request: StrategyOperateRequest, user_id: int):
        # 1. 验证请求参数
        # 2. 获取策略实例
        # 3. 根据操作类型执行对应的操作（启动、暂停、停止）
        try:
            global_message_request = GlobalMessageRequest(
                type=GlobalMessageType.STRATEGY_OPERATE,
                target_id=request.strategy_id,
                data={
                    "user_id": user_id,
                    "operate": request.operate
                }
            )
            service = await get_global_message_service()
            result = await service.send_request(global_message_request)
            if result is None:
                raise Exception(MessageKeys.Strategy.RPC_TIMEOUT)

            logger.info(f"result:{result}")
            if result.success is not True:
                raise Exception(result.error)

            return result.data

        except Exception as e:
            raise e

    async def get_strategy_running_list(self, api_id: int, user_id: int) -> StrategyInstanceListResp:
        """获取策略运行列表"""
        try:
            instance_list: List[StrategyRunningParams] = await StrategyInstanceRepo.list_by_user_api(user_id, api_id)
            total = len(instance_list)
            meta_list = [
                StrategyRunningMetaBase.model_validate(instance, from_attributes=True)
                for instance in instance_list
            ]

            return StrategyInstanceListResp(
                total=total,
                instance_list=meta_list
            )
        except Exception as e:
            logger.exception(str(e))
            raise e

    async def get_strategy_position_overview(self, strategy_id: str, user_id: int) -> Optional[StrategyPositionListResp]:
        """获取策略持仓列表"""
        try:
            request = GlobalMessageRequest(
                type=GlobalMessageType.STRATEGY_POSITION,
                target_id=strategy_id,
                data={"user_id": user_id}
            )
            service = await get_global_message_service()
            response = await service.send_request(request)
            if not response or not response.data:
                raise Exception(MessageKeys.Strategy.STRATEGY_POSITION_NOT_EXIST)

            return StrategyPositionListResp.model_validate(response.data)
        except Exception as e:
            logger.exception(str(e))
            raise e

    async def get_strategy_risk_overview(self, strategy_id: str, user_id: int) -> Optional[StrategyRiskResp]:
        """获取策略持仓风险"""
        try:
            request = GlobalMessageRequest(
                type=GlobalMessageType.STRATEGY_RISK,
                target_id=strategy_id,
                data={"user_id": user_id}
            )
            service = await get_global_message_service()
            response = await service.send_request(request)
            if not response or not response.data:
                raise Exception(MessageKeys.Strategy.STRATEGY_RISK_NOT_EXIST)

            return StrategyRiskResp.model_validate(response.data)
        except Exception as e:
            logger.exception(str(e))
            raise e

    async def get_order_snap(self, order_snap: OrderSnap, user_id: int) -> Optional[OrderSnapItem]:
        """获取订单快照"""
        try:
            return await OrderSnapRepo.get_unique_snap(order_snap, user_id)
        except Exception as e:
            logger.exception(
                f"get_order_snap failed: client_order_id={order_snap.client_order_id}, "
                f"strategy_id={order_snap.strategy_id}, "
                f"operate_type={order_snap.operate_type}, user_id={user_id}"
            )
            raise e

    async def list_strategy_logs(
        self,
        strategy_id: str,
        user_id: int,
        page: int = DEFAULT_PAGE,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> StrategyLogListResp:
        """查询策略运行日志"""
        return await StrategyLogRepo.list_by_strategy(
            user_id=user_id,
            strategy_id=strategy_id,
            page=page,
            page_size=page_size,
        )