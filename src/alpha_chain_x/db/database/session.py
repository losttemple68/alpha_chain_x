# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from asyncio.events import AbstractEventLoop
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
    AsyncEngine
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session
from alpha_chain_x.config.settings import settings
from alpha_chain_x.infrastructure.logging.logger_factory import logger

sync_engine: Optional[Engine] = None
async_engine: Optional[AsyncEngine] = None
SyncSessionLocal: Optional[sessionmaker[Session]] = None
AsyncSessionLocal: Optional[async_sessionmaker[AsyncSession]] = None

Base = declarative_base()

def init_async_database():
    """初始化异步数据库连接"""
    global async_engine, AsyncSessionLocal

    # 异步数据库配置
    ASYNC_DB_URL = (
        f"postgresql+asyncpg://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@"
        f"{settings.POSTGRES_SERVER}:{settings.POSTGRES_INTERNAL_PORT}/{settings.POSTGRES_DB}"
    )

    # 异步引擎
    async_engine = create_async_engine(
        ASYNC_DB_URL,
        echo=settings.DB_ECHO,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
    )

    # 异步会话工厂
    AsyncSessionLocal = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    return async_engine


async def init_database():
    """初始化所有数据库连接（兼容旧版本）"""
    print("init_database...")
    init_async_database()


def close_sync_database():
    """关闭同步数据库连接"""
    global sync_engine, SyncSessionLocal

    if sync_engine:
        try:
            sync_engine.dispose()
        except Exception as e:
            print(f"关闭同步数据库引擎时出错: {e}")
        finally:
            sync_engine = None

    SyncSessionLocal = None


def close_async_database():
    """关闭异步数据库连接"""
    global async_engine, AsyncSessionLocal

    if async_engine:
        try:
            import asyncio
            try:
                # 如果有运行的事件循环
                loop: AbstractEventLoop = asyncio.get_running_loop()
                # 创建异步关闭任务
                asyncio.create_task(async_engine.dispose())
            except RuntimeError:
                # 没有运行的事件循环，同步关闭
                asyncio.run(async_engine.dispose())
        except Exception as e:
            print(f"关闭异步数据库引擎时出错: {e}")
        finally:
            async_engine = None

    AsyncSessionLocal = None


async def close_database():
    """关闭所有数据库连接"""
    logger.debug("关闭数据库连接...")
    close_sync_database()
    close_async_database()


@asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """异步会话上下文管理器"""
    if not AsyncSessionLocal:
        raise RuntimeError("异步数据库未初始化，请先调用 init_async_database()")

    session = AsyncSessionLocal()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()