# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import Enum


class BaseEnum(Enum):
    """基础枚举类，提供通用方法"""
    @classmethod
    def values(cls):
        """获取枚举类的所有值"""
        return [item.value for item in cls]

    @classmethod
    def is_valid(cls, value):
        """检查给定值是否在枚举类中"""
        return value in cls.values()





