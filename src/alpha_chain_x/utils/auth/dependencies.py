# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Optional, Dict, Any
from alpha_chain_x.utils.auth.jwt.jwt_manager import jwt_manager


security = HTTPBearer(auto_error=False)

async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Dict[str, Any]:
    """获取当前用户信息（包含token验证）"""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少认证token"
        )

    token = credentials.credentials

    try:
        # 验证token
        payload = jwt_manager.verify_token(token)
        # 检查token类型
        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="token类型无效"
            )

        # 将用户信息存储到request.state中
        request.state.user = {
            "id": payload.get("sub"),
            "token": token,
            "payload": payload
        }

        return {
            "user_id": payload.get("sub"),
            "token": token,
            "payload": payload
        }

    except ValueError as e:
        logger.error(f"token验证失败: token:{token} error:{str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"token验证失败: {str(e)}"
        )


async def get_current_user_token(
    current_user: Dict = Depends(get_current_user)
) -> Optional[str]:
    """获取当前用户的token"""
    return current_user.get("token")


async def get_current_user_id(
    current_user: Dict = Depends(get_current_user)
) -> Optional[int]:
    """获取当前用户的ID"""
    user_id = current_user.get("user_id")
    if user_id is None:
        return None
    
    # 确保user_id是字符串或数字类型
    try:
        return int(user_id)
    except (ValueError, TypeError):
        return None


async def get_current_user_id_dependency(
    current_user: Dict = Depends(get_current_user)
) -> Optional[int]:
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户未认证"
        )

    # 获取用户ID
    user_id = current_user.get("user_id")
    
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户ID不存在"
        )

    # 验证用户ID
    if not user_id or not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户ID无效"
        )

    return int(user_id)


async def get_admin_user_id(user_id: int = Depends(get_current_user_id)) -> int:
    """获取管理员用户ID"""
    # 这里可以添加管理员验证逻辑，例如检查用户ID是否在管理员列表中
    # 如果不是管理员，可以抛出HTTP异常
    return user_id