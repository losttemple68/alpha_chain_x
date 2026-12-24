# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import datetime
import logging
import os
import traceback
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler
from typing import Optional, Union
from alpha_chain_x.config.settings import settings


class UvicLogger:
    def __init__(
        self,
        name: str = 'UvicLogger',
        level: int = settings.LOG_LEVEL,
        log_file: Optional[Union[str, Path]] = None,
        format_str: str = '[{level}] | {timestamp} | {file}:{line} | {message}',
        date_format: str = '%Y%m%d',
        max_bytes: int = 500 * 1024 * 1024,
        backup_count: int = 5,
    ):
        self.name = name
        self.level = level
        self.log_file = log_file
        self.format_str = format_str
        self.date_format = date_format
        self.max_bytes = max_bytes
        self.backup_count = backup_count

        self.logger = logging.getLogger(name)
        self.logger.setLevel(self.level)
        self.logger.propagate = False

        # 清理历史handler，避免重复输出
        for h in self.logger.handlers[:]:
            self.logger.removeHandler(h)

        self.formatter = logging.Formatter(
            '%(asctime)s | %(levelname)s | %(filename)s:%(lineno)d | %(message)s'
        )

        self._file_handler: Optional[RotatingFileHandler] = None
        self._current_log_path: Optional[str] = None

        # 异步队列与消费任务，初始化仅声明，不启动
        self.log_queue: asyncio.Queue = asyncio.Queue()
        self._consumer_task: Optional[asyncio.Task] = None
        self._task_started: bool = False

    def _get_log_path(self) -> Optional[str]:
        if not self.log_file:
            return None
        current_date = datetime.datetime.now().strftime(self.date_format)
        return str(self.log_file).format(date=current_date)

    def _init_handler(self):
        log_path = self._get_log_path()
        if not log_path:
            return

        # 日期没变且handler已存在，无需重建
        if self._current_log_path == log_path and self._file_handler:
            return

        log_dir = os.path.dirname(log_path)
        os.makedirs(log_dir, exist_ok=True)

        # 关闭旧句柄
        if self._file_handler:
            self._file_handler.close()
            self.logger.removeHandler(self._file_handler)

        handler = RotatingFileHandler(
            log_path,
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        handler.setFormatter(self.formatter)
        self.logger.addHandler(handler)
        self._file_handler = handler
        self._current_log_path = log_path

    def _get_caller(self) -> tuple[str, int]:
        import inspect
        for frame in inspect.stack():
            filename = os.path.basename(frame.filename)
            if "uvic_logger" in filename or "logger" in filename:
                continue
            return filename, frame.lineno
        return "unknown", 0

    def _write_sync(self, level: int, message: str):
        try:
            if level < self.level:
                return
            self._init_handler()
            filename, lineno = self._get_caller()

            record = self.logger.makeRecord(
                name=self.logger.name,
                level=level,
                fn=filename,
                lno=lineno,
                msg=message,
                args=(),
                exc_info=None
            )
            self.logger.handle(record)
        except Exception:
            pass

    async def _consumer(self):
        """后台异步消费队列，只由start()启动"""
        try:
            while True:
                level, msg = await self.log_queue.get()
                try:
                    self._write_sync(level, msg)
                except Exception:
                    pass
                self.log_queue.task_done()
        except asyncio.CancelledError:
            # 任务被正常取消，静默退出
            return

    async def start(self):
        """【关键】异步启动消费任务，必须在事件循环已运行时调用"""
        if self._task_started and self._consumer_task and not self._consumer_task.done():
            return
        self._consumer_task = asyncio.create_task(self._consumer())
        self._task_started = True

    async def _log(self, level: int, message: str):
        await self.log_queue.put((level, message))

    # ==================== 异步日志接口 ====================
    async def debug_async(self, msg): await self._log(logging.DEBUG, msg)
    async def info_async(self, msg): await self._log(logging.INFO, msg)
    async def warning_async(self, msg): await self._log(logging.WARNING, msg)
    async def error_async(self, msg): await self._log(logging.ERROR, msg)
    async def critical_async(self, msg): await self._log(logging.CRITICAL, msg)

    async def exception_async(self, msg: str):
        exc = traceback.format_exc()
        await self.error_async(f"{msg}\n{exc}")

    # ==================== 同步日志接口（原有业务直接调用） ====================
    def debug(self, msg): self._write_sync(logging.DEBUG, msg)
    def info(self, msg): self._write_sync(logging.INFO, msg)
    def warning(self, msg): self._write_sync(logging.WARNING, msg)
    def error(self, msg): self._write_sync(logging.ERROR, msg)
    def critical(self, msg): self._write_sync(logging.CRITICAL, msg)

    def exception(self, msg: str):
        exc = traceback.format_exc()
        self.error(f"{msg}\n{exc}")

    def print_full_stack(self):
        stack = self._get_full_stack()
        self.logger.info(stack)

    def _get_full_stack(self) -> str:
        import traceback
        stack_list = traceback.extract_stack()
        stack_lines = []
        for frame_summary in stack_list:
            filename = os.path.basename(frame_summary.filename)
            line_no = frame_summary.lineno
            func_name = frame_summary.name
            stack_lines.append(f"  File \"{filename}\", line {line_no}, in {func_name}")
        return "\n".join(stack_lines)

    async def flush(self):
        """等待队列所有日志落地"""
        await self.log_queue.join()

    async def close(self):
        """优雅关闭：刷完队列→取消任务→关闭文件句柄"""
        await self.flush()
        if self._consumer_task is not None:
            self._consumer_task.cancel()
            try:
                await self._consumer_task
            except asyncio.CancelledError:
                pass
        self._task_started = False

        if self._file_handler:
            self._file_handler.close()