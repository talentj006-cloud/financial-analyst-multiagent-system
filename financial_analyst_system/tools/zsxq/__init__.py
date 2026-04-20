#!/usr/bin/env python3
"""
知识星球 (ZSXQ) 工具包

为金融分析师多Agent系统提供知识星球信息获取能力。
"""
from .search import search_company, search_zsxq
from .auth import get_cookie_headers, COOKIE_FILE

try:
    from .integration import ZSXQInfoCollector
except ImportError:
    ZSXQInfoCollector = None

__all__ = [
    "search_company",
    "search_zsxq",
    "get_cookie_headers",
    "COOKIE_FILE",
    "ZSXQInfoCollector",
]
