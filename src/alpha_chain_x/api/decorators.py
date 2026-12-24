# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import functools
from typing import Callable, Any
from fastapi import HTTPException
from pydantic import ValidationError
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.api.response import APIResponse


def exception_handler(
    message_key: str = MessageKeys.Common.OPERATION_SUCCESS,
) -> Callable:
    def decorator(func: Callable) -> Callable:

        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            try: 
                result = await func(*args, **kwargs)

                # 如果已经是 APIResponse 格式，直接返回
                if isinstance(result, APIResponse):
                    return result

                # 如果函数返回的是字典且已经是标准格式，直接返回
                if isinstance(result, dict) and "code" in result and "message" in result:
                    return result

                # 包装成成功响应
                return APIResponse.success(
                    message_key=MessageKeys.Common.OPERATION_SUCCESS,
                    data=result
                )

            except HTTPException as e:
                # 重新抛出 FastAPI 的 HTTPException
                raise e

            except ValidationError as e:
                # 处理 Pydantic 验证错误
                logger.exception(f"数据验证错误: {str(e)}")
                return APIResponse.validation_error(
                    message_key=MessageKeys.Common.VALIDATION_ERROR
                )

            except ValueError as e:
                logger.exception(f"参数验证错误: {str(e)}")
                return APIResponse.error(
                    message_key=MessageKeys.Common.PARAM_ERROR
                )

            except Exception as e:
                # 检查是否有自定义异常处理器
                error_message_key = str(e)
                if MessageKeys.is_message_key(error_message_key):
                    logger.exception(f"参数验证错误: {str(e)}")
                    return APIResponse.error(
                        message_key=error_message_key
                    )

                # 默认异常处理
                logger.exception(f"处理请求失败: {str(e)}")
                return APIResponse.server_error(
                    message_key=MessageKeys.Common.SYSTEM_ERROR
                )

        return wrapper

    return decorator


# 快速使用的预设装饰器
def api_handler(func: Callable) -> Callable:
    """API 接口通用异常处理器"""
    return exception_handler()(func)