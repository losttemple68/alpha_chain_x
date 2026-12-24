# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.services.strategy.exector.grid.base_grid import BaseGrid
from alpha_chain_x.services.strategy.exector.grid.grid_hooks import SpotGridHooks


class SpotGridStrategy(BaseGrid):
    def __init__(self, strategy_instance, api_info):
        super().__init__(strategy_instance, api_info)
        self._logic = SpotGridHooks(self)

    async def initialize(self):
        await super().initialize()
        self.order_manager.log_all_positions()

    def _can_place_order(self, side):
        return self._logic.can_place_order(side)

    def _cal_close_quantity(self, order):
        return self._logic.cal_close_quantity(order)

    def _calc_order_cap(self):
        return self._logic.calc_order_cap()