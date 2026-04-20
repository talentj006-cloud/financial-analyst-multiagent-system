#!/usr/bin/env python3
"""知识星球命令行搜索工具"""
import asyncio
import json
import sys
from urllib.parse import quote

import aiohttp

from .auth import get_cookie_headers


async def search(keyword, count=20):
    """搜索知识星球"""
    headers = get_cookie_headers()
    print(f"🔍 搜索: '{keyword}'")

    url = f'https://api.zsxq.com/v2/search/topics?keyword={quote(keyword)}&count={count}'

    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as resp:
            return await resp.json()


def display(results, keyword):
    """显示结果"""
    if not results.get('succeeded'):
        print(f"❌ 搜索失败: {results.get('error_message', '未知错误')}")
        return

    topics = results.get('resp_data', {}).get('topics', [])

    if not topics:
        print("❌ 没有找到相关讨论")
        return

    print(f"\n{'='*70}")
    print(f"📊 找到 {len(topics)} 条关于 '{keyword}' 的讨论")
    print(f"{'='*70}\n")

    for i, item in enumerate(topics, 1):
        topic = item.get('topic', {})
        group = item.get('group', {})

        if topic.get('type') == 'talk':
            content = topic.get('talk', {}).get('text', '')
            author = topic.get('talk', {}).get('owner', {}).get('name', '未知')
        elif topic.get('type') == 'qanda':
            content = topic.get('answer', {}).get('text', '')
            author = topic.get('answer', {}).get('owner', {}).get('name', '未知')
        else:
            content = ''
            author = '未知'

        title = topic.get('title') or (content[:50] + '...' if len(content) > 50 else content)

        print(f"{i}. [{group.get('name', '未知星球')}] {title[:60]}")
        print(f"   👤 {author} | 📅 {topic.get('create_time', '')[:10]} | 👍{topic.get('likes_count', 0)}")
        content_preview = content[:150] + '...' if len(content) > 150 else content
        print(f"   📝 {content_preview}")
        print()


async def main():
    if len(sys.argv) < 2:
        print("="*70)
        print("知识星球搜索工具")
        print("="*70)
        print()
        print("用法: python -m zsxq.cli <关键词> [数量]")
        print("示例:")
        print("  python -m zsxq.cli 世运电路")
        print("  python -m zsxq.cli 人工智能 50")
        sys.exit(1)

    keyword = sys.argv[1]
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20

    results = await search(keyword, count)
    display(results, keyword)


if __name__ == "__main__":
    asyncio.run(main())
