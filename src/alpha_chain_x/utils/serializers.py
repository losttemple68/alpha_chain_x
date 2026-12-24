# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import Enum
import json
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, create_model
from typing import Any, Optional, Dict, Type
from sqlalchemy.sql.functions import now
from alpha_chain_x.infrastructure.logging.logger_factory import logger


def serialize_to_json(obj: Any) -> Any:
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, BaseModel):
        return serialize_to_json(obj.model_dump())
    if isinstance(obj, dict):
        return {k: serialize_to_json(v) for k, v in obj.items() if not is_sql_func(v)}
    if isinstance(obj, (list, tuple, set)):
        return [serialize_to_json(item) for item in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    if is_sql_func(obj):
        return None
    if hasattr(obj, "__dict__"):
        return serialize_to_json({k: v for k, v in obj.__dict__.items() if not k.startswith("_")})
    return obj


def is_sql_func(value: Any) -> bool:
    return hasattr(value, "type") or type(value) is type(now())


def _parse_json_raw(message: Any) -> Optional[Dict[str, Any]]:
    if isinstance(message, dict):
        return message
    if isinstance(message, str):
        try:
            return json.loads(message)
        except json.JSONDecodeError:
            logger.error(f"JSON 解析失败: {message}...")
    return None


def safe_parse_json(message: Any) -> Optional[Dict[str, Any]]:
    return _parse_json_raw(message)


def safe_parse_rpc_data(raw: Any, expect_type: type) -> Any:
    if raw is None:
        return [] if expect_type is list else {}

    data = _parse_json_raw(raw)
    if data is None:
        return [] if expect_type is list else {}

    data = serialize_to_json(data)
    if not isinstance(data, expect_type):
        logger.error(
            f"rpc返回类型不匹配，期望 {expect_type.__name__}，实际 {type(data).__name__}, value={data}"
        )
        return [] if expect_type is list else {}
    return data


def to_serializable(
    result: Any,
    return_list: bool,
    to_model: Optional[Type[BaseModel]] = None
) -> Any:
    if result is None:
        return [] if return_list else None

    def _serialize_item(item: Any) -> Any:
        if isinstance(item, datetime):
            return item
        if hasattr(item, "to_dict"):
            data = item.to_dict()
        else:
            data = item
        if to_model is not None and isinstance(data, dict):
            return to_model(**data)
        return data

    if isinstance(result, list):
        return [_serialize_item(r) for r in result]
    return _serialize_item(result)


def clean_indicator_row_dict(row: Any) -> dict:
    row_dict = to_serializable(row, return_list=False)
    row_dict.pop("id", None)
    row_dict.pop("created_at", None)
    row_dict.pop("updated_at", None)
    return row_dict


def create_pydantic_from_orm(
    orm_model: Any,
    name: str,
    exclude_fields: Optional[list] = None
) -> Any:
    exclude_fields = exclude_fields or []
    field_definitions = {}
    for col in orm_model.__mapper__.columns:
        field_name = col.key
        if field_name in exclude_fields:
            continue
        python_type = col.type.python_type
        default_value = None
        if col.default is not None and not callable(col.default):
            default_value = col.default.arg
            if python_type == Decimal and isinstance(default_value, (int, float, str)):
                default_value = Decimal(str(default_value))
        else:
            if python_type == Decimal:
                default_value = Decimal("0")
            elif python_type in (int, float):
                default_value = 0
        if col.primary_key:
            field_type = Optional[python_type]
            default_value = None
        else:
            field_type = Optional[python_type] if col.nullable else python_type
        field_definitions[field_name] = (field_type, default_value)
    return create_model(
        name,
        **field_definitions,
        __model_config__=ConfigDict(
            from_attributes=True,
            validate_assignment=True
        )
    )


def mask_api_key(api_key: str) -> str:
    if not api_key or len(api_key) <= 8:
        return api_key
    return api_key[:8] + "*" * 8 + api_key[-2:]


def parse_and_clean_params(v: Any) -> Optional[Dict[str, Any]]:
    if not v:
        return None
    if isinstance(v, (str, bytes, bytearray)):
        try:
            v = json.loads(v)
        except json.JSONDecodeError:
            return None
    if isinstance(v, dict):
        cleaned: Dict[str, Any] = {}
        for k, val in v.items():
            cleaned[k] = None if (isinstance(val, str) and val.strip() == "") else val
        return cleaned
    return None
