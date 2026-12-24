# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
import os
from fastapi import Request
from typing import Dict, Optional, Any

from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.models.enums.common import Language


def load_locales() -> Dict[str, Dict[str, str]]:
    """加载所有语言包"""
    locales = {}
    locales_dir = os.path.join(os.path.dirname(__file__), "locales")

    for lang_enum in Language:  # lang_enum 是 Language 枚举实例
        # 获取枚举的字符串值
        lang_code = lang_enum.value  # 这会得到 "zh-CN"
        file_path = os.path.join(locales_dir, f"{lang_code}.json")
        logger.info(f'file_path:{file_path}')
        
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                locales[lang_code] = json.load(f)  # 使用 lang_code 作为键
        except FileNotFoundError:
            # 如果语言文件不存在，使用空字典
            logger.info(f"Language file {file_path} not found.")
            locales[lang_code] = {}

    return locales


# 全局语言包
_LOCALES = load_locales()


def get_current_language(
    request: Optional[Request | Any] = None,
    accept_language: Optional[str] = None,
    ws_lang: Optional[str] = None  # 新增：专门给 WebSocket 使用
) -> str:
    """获取当前语言（兼容 HTTP + WebSocket）"""
    # ======================
    # 优先级 0：WebSocket 传入的语言（最高）
    # ======================
    if ws_lang:
        ws_lang = ws_lang.strip()
        if Language.is_valid(ws_lang):
            logger.info(f"从 WebSocket 查询参数获取语言: {ws_lang}")
            return ws_lang

    # ======================
    # 无 request → 默认
    # ======================
    if request is None:
        logger.info("无 request 对象，使用默认语言")
        return Language.ZH_CN

    # ======================
    # 优先级 1：X-Language 请求头
    # ======================
    if hasattr(request, 'headers'):
        lang = request.headers.get('X-Language', '').strip()
        if lang and Language.is_valid(lang):
            logger.info(f"从 X-Language 头获取语言: {lang}")
            return lang

    # ======================
    # 优先级 2：Accept-Language
    # ======================
    accept_lang = accept_language or (request.headers.get('Accept-Language', '') if hasattr(request, 'headers') else '')
    if accept_lang:
        for lang_part in accept_lang.split(","):
            lang = lang_part.split(";")[0].strip()
            if lang and Language.is_valid(lang):
                return lang

    # ======================
    # 默认
    # ======================
    # logger.info(f"使用默认语言: {Language.ZH_CN}")
    return Language.ZH_CN


def gettext(key: str, lang: Optional[str] = None, **kwargs) -> str:
    """获取翻译文本"""
    if lang is None:
        lang = Language.ZH_CN

    # 获取翻译文本
    message = _LOCALES.get(lang, {}).get(key, key)

    # 格式化参数
    if kwargs:
        try:
            message = message.format(**kwargs)
        except (KeyError, ValueError):
            pass

    return message