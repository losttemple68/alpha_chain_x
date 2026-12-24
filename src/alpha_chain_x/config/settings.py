# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AnyUrl, EmailStr, SecretStr, BeforeValidator, computed_field
from typing import Annotated, Any, Optional
import logging

ENV_PATH = ".env"

def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",")]
    elif isinstance(v, list | str):
        return v
    raise ValueError(v)


class Settings(BaseSettings):
    """
    应用配置类
    从环境变量、.env 文件加载配置，并提供类型验证和默认值
    使用 pydantic-settings 进行配置管理
    """
    model_config = SettingsConfigDict(
        env_file=ENV_PATH,
        env_ignore_empty=True,
        extra="ignore"
    )

    # ==================== API 配置 ====================
    API_V1_STR: str = "/api/v1"
    FRONTEND_HOST: str = "http://localhost:5173"

    # ==================== CORS 跨域配置 ====================
    BACKEND_CORS_ORIGINS: Annotated[
        list[AnyUrl] | str, BeforeValidator(parse_cors)
    ] = []

    @computed_field
    @property
    def all_cors_origins(self) -> list[str]:
        origins = [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS]
        origins.append(self.FRONTEND_HOST)
        return origins

    # ==================== 项目信息 ====================
    PROJECT_NAME: str = "default-project"
    PLATFORM_INVITATION_CODE: str = "alpha_chain_x"
    DEBUG_MODE: bool = False
    SYSTEM_INVITE_CODE: str = "ALPHAX"
    ENCRYPTION_KEY: str = "default-encrypt-key-123456"

    # ==================== 数据库配置 ====================
    DB_DRIVER: str = "postgresql"
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_INTERNAL_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "default_db"

    # SQLAlchemy
    DB_ECHO: bool = True
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    # ==================== REDIS 配置 ====================
    REDIS_HOST: str = "localhost"
    REDIS_PASSWORD: str = ""
    REDIS_INTERNAL_PORT: int = 6379
    REDIS_DECODE_RESPONSES: bool = True
    REDIS_MAX_CONNECTIONS: int = 50
    REDIS_SOCKET_TIMEOUT: int = 10
    REDIS_SOCKET_CONNECT_TIMEOUT: int = 5
    REDIS_RETRY_ON_TIMEOUT: bool = True
    REDIS_SOCKET_KEEPALIVE_OPTIONS: dict[int, int] = {
        6: 10,
        17: 3,
        18: 3
    }

    # ==================== 邮箱服务 ====================
    EMAIL_USERNAME: Optional[EmailStr] = None
    EMAIL_PASSWORD: SecretStr = SecretStr("")
    EMAIL_FROM: Optional[EmailStr] = None
    EMAIL_PORT: int = 587
    EMAIL_SERVER: str = "smtp.qq.com"
    EMAIL_STARTTLS: bool = True
    EMAIL_SSL_TLS: bool = False
    EMAIL_USE_CREDENTIALS: bool = True
    EMAIL_VALIDATE_CERTS: bool = True

    # ==================== 日志配置 ====================
    LOG_LEVEL: int = logging.DEBUG

    # ===================== JWT =========================
    JWT_SECRET_KEY: str = "default-secret-key-for-development-only"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_DAYS: int = 70
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # =================== PROXY =========================
    PROXY_URL: Optional[str] = None

    # ===================== 交易所 ======================
    BINANCE_API_KEY: str = ""       # 公共api_key，用来查资金费率


settings = Settings()