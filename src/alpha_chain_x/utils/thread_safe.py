# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import threading
import asyncio
from collections.abc import MutableMapping, MutableSequence
from typing import Generic
from typing import Dict, List, Iterator, TypeVar, Any, Optional
from alpha_chain_x.infrastructure.logging.logger_factory import logger

K = TypeVar("K")
V = TypeVar("V")
T = TypeVar("T")


class ThreadSafeDict(MutableMapping[K, V]):
    def __init__(self) -> None:
        self._store: Dict[K, V] = {}
        self._lock = threading.Lock()


    def __getitem__(self, key: K) -> V:
        with self._lock:
            return self._store[key]


    def __setitem__(self, key: K, value: V) -> None:
        with self._lock:
            self._store[key] = value


    def __delitem__(self, key: K) -> None:
        with self._lock:
            del self._store[key]


    def __iter__(self) -> Iterator[K]:
        with self._lock:
            return iter(self._store.copy())


    def __len__(self) -> int:
        with self._lock:
            return len(self._store)


    def get(self, key: K, default: Any = None) -> Any:
        with self._lock:
            return self._store.get(key, default)


    def copy(self):
        with self._lock:
            return self._store.copy()


class ThreadSafeList(MutableSequence[T]):
    def __init__(self) -> None:
        self._list: List[T] = []
        self._lock = threading.Lock()


    def __getitem__(self, i: Any) -> Any:
        with self._lock:
            return self._list[i]


    def __setitem__(self, i: Any, value: Any) -> None:
        with self._lock:
            self._list[i] = value


    def __delitem__(self, i: Any) -> None:
        with self._lock:
            del self._list[i]

    def __len__(self) -> int:
        with self._lock:
            return len(self._list)


    def __iter__(self) -> Iterator[T]:
        with self._lock:
            return iter(self._list.copy())


    def insert(self, index: int, value: T) -> None:
        with self._lock:
            self._list.insert(index, value)


    def append(self, value: T) -> None:
        with self._lock:
            self._list.append(value)


    def pop(self, index: int = -1) -> T:
        with self._lock:
            return self._list.pop(index)

    def copy(self):
        with self._lock:
            return self._list.copy()


class ThreadSafeValue(Generic[T]):
    """
    通用线程安全值包装类
    用于安全地在多线程间读写单个变量（bool/int/str/object等）
    """
    def __init__(self, initial_value: Optional[T] = None) -> None:
        self._value: Optional[T] = initial_value
        self._lock = threading.Lock()


    @property
    def value(self) -> Optional[T]:
        """获取值（线程安全）"""
        with self._lock:
            return self._value


    @value.setter
    def value(self, new_value: T) -> None:
        """设置值（线程安全）"""
        with self._lock:
            self._value = new_value


    def get(self) -> Optional[T]:
        """同 .value，兼容风格"""
        with self._lock:
            return self._value


    def set(self, new_value: T) -> None:
        """同 .value = xx，兼容风格"""
        with self._lock:
            self._value = new_value


    def compare_and_swap(self, expected: T, new_value: T) -> bool:
        """
        原子CAS操作：如果当前值 == expected，则设置为 new_value
        成功返回 True，失败返回 False
        """
        with self._lock:
            if self._value == expected:
                self._value = new_value
                return True

            return False


class AtomicAsyncFlag:
    def __init__(self):
        self._value = False
        self._lock = asyncio.Lock()


    async def set_if_not_running(self) -> bool:
        """
        原子操作：
        返回 True = 可以执行
        返回 False = 已有任务在执行
        """
        async with self._lock:
            if self._value:
                return False
            self._value = True
            return True


    def set(self, value: bool):
        self._value = value


    def is_running(self) -> bool:
        return self._value