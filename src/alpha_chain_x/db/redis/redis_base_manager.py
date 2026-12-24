# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import json
from typing import Any, Dict, List, Optional, Type, TypeVar, Union, Tuple

T = TypeVar('T')

class RedisBaseManager:
    """
    Redis 管理类公共基类
    包含所有无 IO 依赖的公共逻辑，同步/异步子类继承此类
    """
    _instances = {}  # 子类复用的实例缓存
    primary_key = 'id'  # 默认主键字段名


    def __init__(self, db: int = 0, index_fields_map: Optional[Dict[Type, List[str]]] = None):
        """
        公共初始化逻辑
        :param db: Redis数据库索引
        :param index_fields_map: 模型类到索引字段的映射
        """
        self.db = db
        self.index_fields_map = index_fields_map or {}
        self._last_connection_test = 0.0  # 上次连接测试时间
        self._connection_test_interval = 30  # 连接测试间隔(秒)


    def _get_primary_key(self, model_class: Type) -> str:
        """【公共】获取模型主键"""
        return self.primary_key


    def _generate_key(self, model_class: Type, id: Union[str, int]) -> str:
        """【公共】生成主键缓存键"""
        return f"{model_class.__name__.lower()}:{self._get_primary_key(model_class)}:{id}"


    def _generate_index_key(self, model_class: Type, field: str, value: Any) -> str:
        """【公共】生成索引键"""
        return f"{model_class.__name__.lower()}:idx:{field}:{value}"


    def register_model(self, model_class: Type, index_fields: List[str]):
        """【公共】动态注册模型及其索引字段"""
        self.index_fields_map[model_class] = index_fields


    def _parse_query_kwargs(self, model_class: Type, **kwargs) -> Optional[Union[str, int, Tuple[str, Any]]]:
        """【公共】解析查询参数，判断是否为主键/单索引查询"""
        # 情况1：主键查询
        primary_key = self._get_primary_key(model_class)
        if primary_key in kwargs and len(kwargs) == 1:
            return kwargs[primary_key]

        # 情况2：单索引字段查询
        if len(kwargs) == 1:
            field, value = next(iter(kwargs.items()))
            if field in self.index_fields_map.get(model_class, []):
                return (field, value)  # 返回元组

        return None


    def _prepare_cache_items(self, result: Optional[Union[T, List[T]]], return_list: bool) -> List[T]:
        """【公共】预处理缓存数据项"""
        if not result:
            return []
        
        if return_list:
            # 如果要求返回列表，确保结果是列表
            return result if isinstance(result, list) else [result]
        else:
            # 如果不要求返回列表，也返回列表但只有一个元素
            return [result] if not isinstance(result, list) else result

    def _validate_obj_to_dict(self, obj: T):
        """【公共】验证对象是否有to_dict方法"""
        if not hasattr(obj, 'to_dict'):
            raise AttributeError(f"Object {obj} of type {type(obj).__name__} must implement 'to_dict()'")


    def _get_index_fields_for_model(self, model_class: Type) -> List[str]:
        """【公共】获取模型的索引字段列表"""
        return self.index_fields_map.get(model_class, [])


    def _build_lua_update_kwargs(self, model_class: Type, id: Union[str, int], old_data: dict, new_data: dict) -> dict:
        """【公共】构建Lua更新脚本的参数"""
        return {
            "main_key": self._generate_key(model_class, id),
            "new_data": json.dumps(new_data),
            "old_data": json.dumps(old_data),
            "index_data": json.dumps({
                k: new_data.get(k)
                for k in self._get_index_fields_for_model(model_class)
            })
        }


    def _collect_delete_keys(self, model_class: Type, obj: T) -> List[str]:
        """【公共】收集需要删除的缓存键"""
        primary_key = self._get_primary_key(model_class)
        obj_id = getattr(obj, primary_key)
        keys_to_delete = [self._generate_key(model_class, obj_id)]

        for field in self._get_index_fields_for_model(model_class):
            value = getattr(obj, field)
            if value is not None:
                keys_to_delete.append(self._generate_index_key(model_class, field, value))

        return keys_to_delete