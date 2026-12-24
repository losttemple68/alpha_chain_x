# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import time
import hmac
import hashlib
import aiohttp
from typing import Dict, Optional
from alpha_chain_x.config.settings import settings
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.utils.auth.password_handler import password_handler


class ExchangeBaseClient:
    """交易所API基础类，封装通用异步逻辑"""

    MAX_RETRIES = 3
    RETRY_DELAY = 1
    DEFAULT_TIMEOUT = 10
    SUCCESS_CODE = 200

    def __init__(
            self,
            api_key: Optional[str],
            api_secret_encrypted: Optional[str],
            passphrase_encrypted: Optional[str] = None
        ):
        self.api_key = api_key
        self.api_secret_encrypted = api_secret_encrypted
        self.passphrase_encrypted = passphrase_encrypted
        self._session: Optional[aiohttp.ClientSession] = None
        self._session_lock = asyncio.Lock()

    @property
    def api_secret(self) -> str:
        """获取API密钥"""
        api_secret = password_handler.decrypt(self.api_secret_encrypted)
        if not api_secret:
            raise ValueError("API Secret is required")
        
        return api_secret

    def passphrase(self) -> Optional[str]:
        """获取密码"""
        return password_handler.decrypt(ciphertext=self.passphrase_encrypted)

    async def _get_session(self) -> aiohttp.ClientSession:
        """获取HTTP会话"""
        if self._session is None or self._session.closed:
            async with self._session_lock:
                if self._session is None or self._session.closed:
                    self._session = aiohttp.ClientSession()

        return self._session

    async def _make_request(
        self,
        method: str,
        url: str,
        params: Optional[Dict] = None,
        headers: Optional[Dict] = None,
    ):
        """发送HTTP请求"""
        try:
            session = await self._get_session()
            # logger.info(f"{method} {url},proxy:{settings.PROXY_URL}")
            async with session.request(
                method=method,
                url=url,
                params=params,
                headers=headers,
                proxy=settings.PROXY_URL,
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    logger.error(f"HTTP Error [{response.status}]: {await response.text()}")
                
                return None
        except Exception as e:
            logger.exception(str(e))
            return None

    def _sign_data(self, data: str) -> str:
        """生成HMAC-SHA256签名"""
        if not self.api_secret:
            raise ValueError("API Secret is required for signing")

        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            data.encode('utf-8'),
            hashlib.sha256
        )
        return signature.hexdigest()

    def _get_timestamp(self) -> int:
        """获取毫秒时间戳"""
        return int(time.time() * 1000)

    async def close(self):
        """关闭会话"""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None