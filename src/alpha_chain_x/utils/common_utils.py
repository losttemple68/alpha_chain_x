# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import date, datetime
from enum import Enum
from typing import Type, TypeVar, Optional

T = TypeVar("T", bound=Enum)

def enum_values(cls: Type[T]) -> list:
    """获取枚举所有value列表"""
    return [item.value for item in cls]

def enum_is_valid(cls: Type[T], value) -> bool:
    """校验值是否是枚举合法值"""
    return value in enum_values(cls)

def enum_try_parse(cls: Type[T], value) -> Optional[T]:
    """安全转换字符串为枚举"""
    try:
        return cls(value)
    except (ValueError, TypeError):
        return None

def ts_to_iso(ts: int) -> str:
    try:
        from datetime import datetime, timezone
        sec = ts / 1000 if ts > 10**11 else ts
        return datetime.fromtimestamp(sec, tz=timezone.utc).isoformat()
    except Exception:
        return str(ts)


def get_today_start() -> datetime:
    """返回今天零点 datetime（时间部分归零）。"""
    return datetime.combine(date.today(), datetime.min.time())