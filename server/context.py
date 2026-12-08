# -*- coding: utf-8 -*-
"""显式请求上下文（替代隐式全局 player 单例）。

每个进站 HTTP 请求、Batch 子请求或 Admin 调用都会绑定一个 RequestContext：
- account_id: 当前激活存档槽位主键
- owner_index / user_key: 当前会话账号凭证
- uow: 当前请求/Batch 共享的 UnitOfWork 事务边界
- now_ms: 本次请求统一时间戳
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

from store.uow import UnitOfWork


@dataclass
class RequestContext:
    account_id: int
    owner_index: int
    user_key: str
    uow: UnitOfWork
    now_ms: int = 0
    endpoint: str = ""
    is_batch: bool = False

    def __post_init__(self):
        if not self.now_ms:
            self.now_ms = int(time.time() * 1000)


_tls = threading.local()


def current_context() -> RequestContext | None:
    stack = getattr(_tls, "stack", None)
    return stack[-1] if stack else None


@contextmanager
def use_context(ctx: RequestContext):
    stack = getattr(_tls, "stack", None)
    if stack is None:
        stack = []
        _tls.stack = stack
    stack.append(ctx)
    try:
        yield ctx
    finally:
        stack.pop()
