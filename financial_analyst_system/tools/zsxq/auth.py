#!/usr/bin/env python3
"""知识星球认证模块 - Cookie管理"""
import json
import os
from pathlib import Path

COOKIE_FILE = Path.home() / ".zsxq" / "cookies.json"


def get_cookie_headers():
    """获取包含认证信息的请求头"""
    if not COOKIE_FILE.exists():
        raise FileNotFoundError(
            f"知识星球 cookie 文件不存在: {COOKIE_FILE}\n"
            f"请先登录: python scripts/zsxq/login.py"
        )

    with open(COOKIE_FILE, "r", encoding="utf-8") as f:
        cookie_data = json.load(f)

    return {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept": "application/json",
        "Origin": "https://wx.zsxq.com",
        "Referer": "https://wx.zsxq.com/",
        "Cookie": "; ".join([f"{k}={v}" for k, v in cookie_data.items()]),
    }
