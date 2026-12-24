# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import time
from functools import wraps
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy import select, and_
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from typing import TypeVar, Type, List, Optional, Union, Any, Dict
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.serializers import to_serializable
T = TypeVar('T')


# -------------------------- 通用工具函数（同步/异步共用） --------------------------
MAX_RETRIES = 3
RETRY_DELAY = 5

def _build_query_conditions(model_class: Type[T], kwargs: Dict[str, Any]):
    """构建查询条件（同步/异步共用）"""
    conditions = []
    for key, value in kwargs.items():
        if '__in' in key:
            field_name = key.split('__in')[0]
            conditions.append(getattr(model_class, field_name).in_(value))
        elif '__like' in key:
            field_name = key.split('__like')[0]
            conditions.append(getattr(model_class, field_name).like(f'%{value}%'))
        elif '__gte' in key:
            field_name = key.split('__gte')[0]
            conditions.append(getattr(model_class, field_name) >= value)
        elif '__lt' in key:
            field_name = key.split('__lt')[0]
            conditions.append(getattr(model_class, field_name) < value)
        else:
            conditions.append(getattr(model_class, key) == value)

    return conditions


def _apply_order_by_common(query, model_class: Type[T], order_by: Optional[Union[str, List[str]]]):
    """应用排序条件（同步/异步共用）"""
    if not order_by:
        return query
    if isinstance(order_by, str):
        order_by = [order_by]
    for order_item in order_by:
        if order_item.startswith('-'):
            query = query.order_by(getattr(model_class, order_item[1:]).desc())
        else:
            query = query.order_by(getattr(model_class, order_item).asc())
    return query


def _apply_limit_common(query, limit: Optional[int]):
    """应用 LIMIT 限制（同步/异步共用）"""
    if limit and isinstance(limit, int) and limit > 0:
        query = query.limit(limit)
    return query


def _retry_async_query(func):
    """异步查询重试装饰器"""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        last_exception: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            try:
                return await func(*args, **kwargs)
            except (OperationalError, SQLAlchemyError) as e:
                last_exception = e
                if attempt < MAX_RETRIES - 1:
                    logger.warning(f"异步数据库查询失败，第{attempt + 1}次重试: {str(e)[:200]}")
                    await asyncio.sleep(RETRY_DELAY * (attempt + 1))
                else:
                    logger.error(f"异步数据库查询失败，已达最大重试次数: {str(e)[:200]}")
                    raise e
            except Exception as e:
                logger.debug(f'数据库查询失败: {str(e)}')
                raise

        if last_exception:
            raise last_exception

        raise Exception("Unexpected async query failure without exception")

    return wrapper

# -------------------------- FastAPI 异步版本 --------------------------
async def async_find_by_fields(
    model_class: Type[T],
    return_list: bool = False,
    order_by: Optional[Union[str, List[str]]] = None,
    session: Optional[AsyncSession] = None,  # 依赖注入
    to_model: Optional[Type[BaseModel]] = None,
    **kwargs
) -> T:
    """
    FastAPI异步查询方法
    
    Args:
        model_class: 数据库模型类
        return_list: 是否返回列表
        order_by: 排序字段
        session: 数据库会话
        **kwargs: 查询条件
        
    Returns:
        T
    """
    try:
        manage_session = session is None
        if manage_session:
            async with get_async_session() as local_session:
                return await _execute_query_async(
                    session=local_session,
                    model_class=model_class,
                    return_list=return_list,
                    order_by=order_by,
                    manage_session=manage_session,
                    to_model=to_model,
                    **kwargs
                ) # type: ignore
        else:
            return await _execute_query_async(
                session=session,
                model_class=model_class,
                return_list=return_list,
                order_by=order_by,
                manage_session=manage_session,
                to_model=to_model,
                **kwargs
            ) # type: ignore
    except Exception as e:
        logger.exception(f"Async database query failed: {str(e)}")
        return [] if return_list else None # type: ignore


@_retry_async_query
async def _execute_query_async(
    session: AsyncSession,
    model_class: Type[T],
    return_list: bool,
    order_by: Optional[Union[str, List[str]]],
    manage_session: bool,
    limit: Optional[int] = None,
    to_model: Optional[Type[BaseModel]] = None,
    **kwargs
) -> Union[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """执行异步查询"""
    stmt = select(model_class)

    if kwargs:
        conditions = _build_query_conditions(model_class, kwargs)
        stmt = stmt.where(and_(*conditions))

    stmt = _apply_order_by_common(stmt, model_class, order_by)
    stmt = _apply_limit_common(stmt, limit)

    result = await session.execute(stmt)
    scalars_result = result.scalars().all() if return_list else result.scalars().first()

    # 外部管理session时返回对象，否则序列化
    if not manage_session:
        return scalars_result # type: ignore

    return to_serializable(scalars_result, return_list, to_model)