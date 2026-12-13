# -*- coding: utf-8 -*-
"""统一分层异常体系：确保业务失败可回滚事务并准确映射为协议 errorType。"""
from __future__ import annotations


class ServerError(Exception):
    """服务端可预期错误基类。"""

    error_type: int = 1
    default_message: str = "request error"

    def __init__(self, message: str = "", *, error_type: int | None = None, rollback: bool = True):
        msg = str(message or self.default_message)
        super().__init__(msg)
        if error_type is not None:
            self.error_type = int(error_type)
        self.rollback = bool(rollback)


class ProtocolError(ServerError):
    """密文解密失败、Base64/Protobuf 解码失败或非法空请求体。"""

    error_type = -1
    default_message = "invalid protocol payload"


class ValidationError(ServerError):
    """请求参数校验失败（数值越界、缺失必要标识等）。"""

    error_type = 1
    default_message = "invalid parameters"


class BusinessRuleError(ServerError):
    """领域业务规则拒绝。"""

    error_type = 1
    default_message = "business rule violation"


class InsufficientBalance(BusinessRuleError):
    """货币或道具余额不足。"""

    default_message = "insufficient balance"


class AlreadyClaimed(BusinessRuleError):
    """奖励或一次性状态已领取。"""

    default_message = "already claimed"


class LimitExceeded(BusinessRuleError):
    """超出购买/每日/等级等上限。"""

    default_message = "limit exceeded"


class PermissionDenied(BusinessRuleError):
    """权限不足或归属不匹配。"""

    default_message = "permission denied"


class DataConfigError(ServerError):
    """静态配表缺失、奖励组无效或商品配置异常。"""

    error_type = 1
    default_message = "invalid game data configuration"


class PersistenceError(ServerError):
    """数据库持久化或事务提交异常。"""

    error_type = -1
    default_message = "persistence error"
