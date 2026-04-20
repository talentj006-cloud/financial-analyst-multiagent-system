#!/usr/bin/env python3
"""
知识星球扫码登录 - 保存 Cookie
运行后请用微信扫描弹出的二维码
"""
import asyncio
import json
import os
from pathlib import Path
from playwright.async_api import async_playwright

COOKIE_FILE = Path.home() / ".zsxq" / "cookies.json"


async def main():
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        print("🌐 正在打开知识星球登录页...")
        await page.goto("https://wx.zsxq.com")

        print("⏳ 请用微信扫描页面上的二维码...")
        print("   （登录成功后程序会自动检测并保存 cookie）")

        # 等待登录成功：检测头像或用户名元素
        logged_in = False
        for attempt in range(120):  # 最多等 2 分钟
            try:
                # 登录成功后会出现头像或特定元素
                avatar = await page.query_selector('img.avatar, .avatar img, [class*="avatar"]')
                if avatar:
                    logged_in = True
                    break
            except Exception:
                pass
            await asyncio.sleep(1)

        if not logged_in:
            print("❌ 等待超时，未检测到登录状态")
            await browser.close()
            return

        print("✅ 登录成功！正在保存 cookie...")

        # 提取关键 cookie
        cookies = await context.cookies("https://wx.zsxq.com")
        cookie_dict = {c["name"]: c["value"] for c in cookies}

        # 保存为系统需要的格式
        output = {
            "zsxq_access_token": cookie_dict.get("zsxq_access_token", ""),
            "abtest_env": cookie_dict.get("abtest_env", "product"),
        }

        with open(COOKIE_FILE, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)

        print(f"✅ Cookie 已保存到: {COOKIE_FILE}")
        print(f"   zsxq_access_token: {output['zsxq_access_token'][:20]}...")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
