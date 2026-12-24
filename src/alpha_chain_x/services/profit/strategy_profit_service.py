# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import Optional
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.pydantic_models.response.profit_resp import StrategyProfitDailyListResp, StrategyProfitSummaryResp
from alpha_chain_x.repository.profit.profit_daily_repo import StrategyProfitDailyRepo
from alpha_chain_x.repository.profit.profit_summary_repo import StrategyProfitSummaryRepo


class StrategyProfitService:
    async def get_strategy_profit_statistics(self, strategy_id: str, user_id: int) -> Optional[StrategyProfitSummaryResp]:
        try:
            response: StrategyProfitSummaryResp = \
                await StrategyProfitSummaryRepo.get_profit_summary(strategy_id, user_id)

            logger.debug(f'response:{response}')
            return response
        except Exception as e:
            logger.exception(str(e))
            raise e


    async def get_strategy_profit_daily_list(self, strategy_id: str, user_id: int) -> Optional[StrategyProfitDailyListResp]:
        try:
            daily_list = await StrategyProfitDailyRepo.get_profit_daily_list(strategy_id, user_id)
            return daily_list
        except Exception as e:
            logger.exception(str(e))
            raise e