# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from functools import wraps
from typing import Dict, Any, Optional, Callable
from fastapi.security import HTTPBearer
from fastapi import HTTPException, status
from .jwt_manager import jwt_manager


class JWTAuthDecorator:
    def __init__(self):
        self.jwt_manager = jwt_manager
        self.security = HTTPBearer(auto_error=False)

    def __call__(self, required_roles: Optional[list] = None, required_permissions: Optional[list] = None):
        """
        主装饰器

        Args:
            required_roles: 需要的角色列表
            required_permissions: 需要的权限列表
        """
        def decorator(func: Callable):
            @wraps(func)
            async def wrapper(*args, **kwargs):
                # 提取request
                request = self._extract_request(args, kwargs)
                if not request:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="无法获取请求对象",
                    )

                # 验证token
                token_data = await self.authenticate(request)

                # 检查角色权限
                # self._check_authorization(token_data, required_roles, required_permissions)

                # 将用户信息添加到参数
                return await self._call_with_user(func, token_data, *args, **kwargs)

            return wrapper
        return decorator

    def _extract_request(self, args, kwargs):
        """从参数中提取request对象"""
        # 尝试从kwargs获取
        request = kwargs.get("request")
        if request:
            return request

        # 尝试从args获取
        for arg in args:
            if hasattr(arg, "headers"):
                return arg

        return None

    async def authenticate(self, request) -> Dict[str, Any]:
        """
        认证并返回token数据

        Args:
            request: FastAPI Request对象

        Returns:
            Dict[str, Any]: token payload数据
        """
        # 从请求头获取token
        authorization: str = request.headers.get("Authorization")
        if not authorization:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少认证token",
            )

        # 提取token
        try:
            scheme, token = authorization.split()
            if scheme.lower() != "bearer":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="认证方案必须是Bearer",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="无效的认证头格式",
            )

        # 验证token
        try:
            payload = self.jwt_manager.verify_token(token)
            return payload
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(e),
            )

    def _check_authorization(
        self,
        token_data: Dict,
        required_roles: Optional[list] = None,
        required_permissions: Optional[list] = None,
    ):
        """检查角色和权限"""
        # 检查角色
        if required_roles:
            user_roles = token_data.get("roles", [])
            if not isinstance(user_roles, list):
                user_roles = [user_roles]

            if not any(role in user_roles for role in required_roles):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"需要以下角色之一: {', '.join(required_roles)}",
                )

        # 检查权限
        if required_permissions:
            user_permissions = token_data.get("permissions", [])
            if not isinstance(user_permissions, list):
                user_permissions = [user_permissions]

            missing_permissions = [perm for perm in required_permissions if perm not in user_permissions]
            if missing_permissions:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"缺少权限: {', '.join(missing_permissions)}",
                )

    async def _call_with_user(self, func: Callable, token_data: Dict, *args, **kwargs):
        """调用原始函数，并注入用户信息"""
        # 从kwargs中移除request（如果存在）
        kwargs_without_request = {k: v for k, v in kwargs.items() if k != "request"}

        # 添加current_user到kwargs
        kwargs_without_request["current_user"] = token_data

        return await func(*args, **kwargs_without_request) if asyncio.iscoroutinefunction(func) else func(*args, **kwargs_without_request)

    def auth_required(self, func: Optional[Callable] = None):
        """认证必需装饰器"""
        if func:
            return self.__call__()(func)

        return self.__call__()

    def role_required(self, *roles: str):
        """角色必需装饰器"""
        return self.__call__(required_roles=list(roles))

    def permission_required(self, *permissions: str):
        """权限必需装饰器"""
        return self.__call__(required_permissions=list(permissions))
