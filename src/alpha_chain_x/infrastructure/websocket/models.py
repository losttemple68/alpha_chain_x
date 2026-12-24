# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
import uuid
from typing import Optional, Any, Dict
from pydantic import BaseModel, Field, field_serializer
from datetime import datetime
from alpha_chain_x.infrastructure.websocket.protocol import WsMessageType


class ClientInfo(BaseModel):
    """客户端信息"""
    client_id: str
    user_id: Optional[int] = None
    token: Optional[str] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    connected_at: datetime = Field(default_factory=datetime.now)
    last_activity: datetime = Field(default_factory=datetime.now)


class WebSocketMessage(BaseModel):
    """WebSocket消息模型"""
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: WsMessageType = Field(default=WsMessageType.CONNECT)
    timestamp: datetime = Field(default_factory=datetime.now)
    metadata: Any

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()  # 将 datetime 转换为字符串
        }

    @field_serializer('metadata')
    def serialize_metadata(self, metadata: Optional[Dict[str, Any]], _info):
        """序列化 metadata 中的 datetime 对象"""
        if metadata is None:
            return None

        # 深度遍历 metadata，转换所有 datetime 对象
        def convert_datetime(obj):
            if isinstance(obj, dict):
                return {k: convert_datetime(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_datetime(item) for item in obj]
            elif isinstance(obj, datetime):
                return obj.isoformat()  # 转换为 ISO 格式字符串
            else:
                return obj

        return convert_datetime(metadata)

    def model_dump_json(self, **kwargs):
        """自定义 JSON 序列化"""
        return json.dumps(self.model_dump(**kwargs), default=self._json_serializer)

    @staticmethod
    def _json_serializer(obj):
        """JSON 序列化处理器"""
        if isinstance(obj, datetime):
            return obj.isoformat()
        raise TypeError(f"Type {type(obj)} not serializable")
