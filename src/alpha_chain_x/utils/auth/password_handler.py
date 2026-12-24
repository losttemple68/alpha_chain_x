# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import re
from typing import Optional
from passlib.context import CryptContext
from cryptography.fernet import InvalidToken, Fernet
from alpha_chain_x.core.constants import MessageKeys
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.config.settings import settings


class PasswordHandler:
    def __init__(self, schemes: list[str] = ["bcrypt"], deprecated: str = "auto"):
        """
        密码处理器初始化
        :param schemes: 支持的哈希算法列表，优先使用 bcrypt
        :param deprecated: 废弃算法策略，auto 自动标记旧算法
        """
        # 密码哈希上下文（bcrypt 抗彩虹表+暴力破解，行业标准）
        self.pwd_context = CryptContext(schemes=schemes, deprecated=deprecated)
        # 加密器初始化（延迟初始化，避免启动失败）
        self.cipher_suite: Optional[Fernet] = None

    def _get_cipher_suite(self) -> Fernet:
        """
        懒加载初始化 Fernet 加密器
        避免配置缺失导致服务无法启动
        """
        if self.cipher_suite is not None:
            return self.cipher_suite

        key = settings.ENCRYPTION_KEY
        if not key:
            logger.critical("ENCRYPTION_KEY 未配置，无法执行加解密操作")
            raise ValueError("ENCRYPTION_KEY 未配置")

        try:
            self.cipher_suite = Fernet(key)
            return self.cipher_suite
        except Exception as e:
            logger.exception(f"Fernet 密钥初始化失败: {str(e)}")
            raise ValueError("无效的 ENCRYPTION_KEY") from e

    def is_password_strong(self, password: str, min_length: int = 8) -> bool:
        """
        强密码校验：长度、大小写、数字、特殊字符、弱口令、连续字符
        :return: 校验通过返回 True，失败抛出明确异常
        """
        # 基础长度校验
        if len(password) < min_length:
            raise Exception(MessageKeys.Auth.PASSWORD_TOO_SHORT.format(min_length=min_length))
        
        # 必须包含大写字母
        if not re.search(r'[A-Z]', password):
            raise Exception(MessageKeys.Auth.PASSWORD_NO_UPPERCASE)
        
        # 必须包含小写字母
        if not re.search(r'[a-z]', password):
            raise Exception(MessageKeys.Auth.PASSWORD_NO_LOWERCASE)
        
        # 必须包含数字
        if not re.search(r'\d', password):
            raise Exception(MessageKeys.Auth.PASSWORD_NO_DIGIT)
        
        # 必须包含特殊字符
        if not re.search(r'[!@#$%^&*(),.?":{}|<>]', password):
            raise Exception(MessageKeys.Auth.PASSWORD_NO_SPECIAL_CHAR)

        # 弱口令黑名单
        weak_patterns = {'123456', 'password', 'qwerty', 'admin', 'welcome'}
        if password.lower() in weak_patterns:
            raise Exception(MessageKeys.Auth.PASSWORD_WEAK_PATTERN)

        # 禁止连续字符（如 abc、123、xyz）
        if self._has_sequential_chars(password):
            raise Exception(MessageKeys.Auth.PASSWORD_SEQUENTIAL_CHARS)

        return True

    def _has_sequential_chars(self, text: str, min_seq: int = 3) -> bool:
        """
        检查是否存在连续递增字符（abc / 123）
        """
        text_lower = text.lower()
        max_index = len(text_lower) - min_seq
        
        for i in range(max_index + 1):
            substr = text_lower[i:i+min_seq]
            # 检查是否为连续递增序列
            is_sequential = all(
                ord(substr[j+1]) - ord(substr[j]) == 1 
                for j in range(len(substr)-1)
            )
            if is_sequential:
                return True
        return False

    def hash_password(self, password: str) -> str:
        """
        密码哈希（bcrypt，不可逆，用于存储）
        """
        return self.pwd_context.hash(password)

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """
        校验明文密码与哈希值是否匹配
        """
        return self.pwd_context.verify(plain_password, hashed_password)

    def encrypt(self, plaintext: Optional[str]) -> Optional[str]:
        """
        对称加密（可逆，用于敏感字段存储）
        """
        if plaintext is None or plaintext.strip() == "":
            return None

        try:
            cipher = self._get_cipher_suite()
            return cipher.encrypt(plaintext.encode("utf-8")).decode("utf-8")
        except Exception as e:
            logger.exception("数据加密失败")
            raise Exception(MessageKeys.Common.ENCRYPTION_FAILED) from e

    def decrypt(self, ciphertext: Optional[str]) -> Optional[str]:
        """
        对称解密
        """
        if ciphertext is None or ciphertext.strip() == "":
            return None

        try:
            cipher = self._get_cipher_suite()
            return cipher.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken:
            logger.error("解密失败：密钥不匹配或密文被篡改")
            raise Exception(MessageKeys.Common.INVALID_TOKEN_OR_KEY)
        except Exception as e:
            logger.exception("数据解密失败")
            raise Exception(MessageKeys.Common.DECRYPTION_FAILED) from e


password_handler = PasswordHandler()