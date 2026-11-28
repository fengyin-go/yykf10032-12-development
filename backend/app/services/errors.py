"""领域错误：服务层在权限不足、归属冲突等场景抛出，路由层统一转成失败结果。"""
from __future__ import annotations


class DomainError(Exception):
    """业务规则不满足时抛出，message 直接展示给操作人员。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
