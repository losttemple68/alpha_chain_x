# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import IntEnum, StrEnum

from alpha_chain_x.core.enums import BaseEnum


class CacheTTL(IntEnum):
    """Redis 缓存过期时间（单位：秒）"""
    ONE_MINUTE = 60
    FIVE_MINUTES = 300
    ONE_HOUR = 3600
    ONE_DAY = 86400
    THREE_DAYS = 259200
    ONE_WEEK = 604800


class RedisDB(IntEnum):
    """Redis 数据库索引枚举（统一管理）"""
    MAIN = 0
    MARKET = 1


class LogLevel(StrEnum):
    """
    数据库日志级别枚举
    """
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class Language(StrEnum, BaseEnum):
    """语言类型"""
    ZH_CN = "zh-CN"


class CaptchaType(BaseEnum, StrEnum):
    """验证码类型"""
    # 认证相关
    REGISTER = "register"                   # 注册
    LOGIN = "login"                         # 登录
    # 安全操作
    CHANGE_PASSWORD = "change_password"     # 修改密码
    UPDATE_PROFILE = "update_profile"       # 更新用户信息


class DelFlag(IntEnum):
    """数据删除标记"""
    NORMAL = 1
    DELETED = 0


DEFAULT_PAGE = 1
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

