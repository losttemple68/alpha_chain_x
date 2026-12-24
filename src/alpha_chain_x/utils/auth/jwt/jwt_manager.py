# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import jwt
from jwt.exceptions import PyJWTError as JWTError
from datetime import datetime, timedelta, UTC
from typing import Dict, Any, Optional
from alpha_chain_x.config.settings import settings


class JWTManager:
    """JWT管理器"""
    def __init__(self):
        self.secret_key = settings.JWT_SECRET_KEY
        self.algorithm = settings.ALGORITHM
        self.access_token_expire = timedelta(days=settings.ACCESS_TOKEN_EXPIRE_DAYS)
        self.refresh_token_expire = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    def create_access_token(self, data: Dict, expires_delta: Optional[timedelta] = None) -> str:
        """创建访问令牌"""
        to_encode = data.copy()
        # 验证必须包含sub字段
        if "sub" not in to_encode:
            raise ValueError("JWT payload must contain 'sub' (subject) claim")

        # 设置过期时间
        if expires_delta:
            expire = datetime.now(UTC) + expires_delta
        else:
            expire = datetime.now(UTC) + self.access_token_expire

        to_encode.update({
            "exp": expire,
            "type": "access",
            "iat": datetime.now(UTC),
        })

        encoded_jwt = jwt.encode(
            to_encode,
            self.secret_key,
            algorithm=self.algorithm,
        )
        return encoded_jwt

    def get_user_id(self, token: Optional[str]) -> Optional[int]:
        """获取用户ID"""
        try:
            if not token:
                return None

            payload = self.verify_token(token)
            user_id = payload.get("sub")
            return user_id
        except Exception:
            return None

    def verify_token(self, token: str) -> Dict[str, Any]:
        """验证令牌并返回payload"""
        try:
            payload = jwt.decode(
                token,
                self.secret_key,
                algorithms=[self.algorithm],
            )
            return payload
        except JWTError as e:
            raise ValueError(f"Token验证失败: {str(e)}")


jwt_manager = JWTManager()
