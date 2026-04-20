#!/usr/bin/env python3
"""
知识星球搜索工具 - 信息搜集员专用
功能：
- 使用官方搜索API检索内容
- 按时间倒序排列（最新的在前）
- 区分文件和主题两类分别排序
"""
import json
import os
import requests
from pathlib import Path
from urllib.parse import quote
from datetime import datetime

from .auth import get_cookie_headers

REPORTS_DIR = Path(__file__).parent.parent.parent / "reports"


def search_zsxq(keyword, count=20):
    """搜索知识星球"""
    headers = get_cookie_headers()
    url = f'https://api.zsxq.com/v2/search/topics?keyword={quote(keyword)}&count={count}'
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.json()


def parse_datetime(dt_str):
    """解析时间字符串"""
    try:
        dt_str = dt_str.replace('+0800', '')
        return datetime.fromisoformat(dt_str)
    except (ValueError, TypeError):
        return datetime.min


def classify_and_sort(results):
    """分类并排序结果"""
    topics_list = []  # 主题/讨论
    files_list = []   # 文件

    for item in results:
        topic = item.get('topic', {})
        group = item.get('group', {})

        topic_type = topic.get('type', 'talk')
        create_time = topic.get('create_time', '')
        create_dt = parse_datetime(create_time)

        # 提取内容和作者
        if topic_type == 'talk':
            talk_data = topic.get('talk', {})
            content = talk_data.get('text', '')
            author = talk_data.get('owner', {}).get('name', '未知')
            files = talk_data.get('files', [])
            has_files = len(files) > 0
        elif topic_type == 'qanda':
            answer_data = topic.get('answer', {})
            content = answer_data.get('text', '')
            author = answer_data.get('owner', {}).get('name', '未知')
            has_files = False
        else:
            content = ''
            author = '未知'
            has_files = False

        result_obj = {
            'topic_id': topic.get('topic_id'),
            'title': topic.get('title') or (content[:60] + '...' if len(content) > 60 else content),
            'content': content[:500] + '...' if len(content) > 500 else content,
            'author': author,
            'create_time': create_time[:10] if create_time else '',
            'create_datetime': create_dt,
            'likes': topic.get('likes_count', 0),
            'comments': topic.get('comments_count', 0),
            'group': group.get('name', '未知星球'),
            'type': topic_type,
            'has_files': has_files
        }

        # 分类
        if has_files:
            files_list.append(result_obj)
        else:
            topics_list.append(result_obj)

    # 按时间倒序排列
    topics_list.sort(key=lambda x: x['create_datetime'], reverse=True)
    files_list.sort(key=lambda x: x['create_datetime'], reverse=True)

    return topics_list, files_list


def format_results(topics_list, files_list, keyword):
    """格式化结果为Markdown"""
    total = len(topics_list) + len(files_list)

    lines = [
        f"# 知识星球搜索结果: {keyword}",
        "",
        f"**搜索时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"**总计**: {total} 条",
        f"**主题/讨论**: {len(topics_list)} 条",
        f"**文件**: {len(files_list)} 条",
        "",
        "---",
        ""
    ]

    # 文件类
    if files_list:
        lines.extend([
            f"## 📎 文件类内容 ({len(files_list)} 条，按时间倒序)",
            ""
        ])
        for i, item in enumerate(files_list, 1):
            lines.extend([
                f"### {i}. 📎 {item['title']}",
                "",
                f"- **来源**: {item['group']}",
                f"- **作者**: {item['author']}",
                f"- **时间**: {item['create_time']}",
                f"- **互动**: 👍{item['likes']} 💬{item['comments']}",
                "",
                f"> {item['content'][:300]}..." if len(item['content']) > 300 else f"> {item['content']}",
                "",
                "---",
                ""
            ])

    # 主题类
    if topics_list:
        lines.extend([
            f"## 📝 主题/讨论 ({len(topics_list)} 条，按时间倒序)",
            ""
        ])
        for i, item in enumerate(topics_list, 1):
            lines.extend([
                f"### {i}. {item['title']}",
                "",
                f"- **来源**: {item['group']}",
                f"- **作者**: {item['author']}",
                f"- **时间**: {item['create_time']}",
                f"- **互动**: 👍{item['likes']} 💬{item['comments']}",
                "",
                f"> {item['content'][:300]}..." if len(item['content']) > 300 else f"> {item['content']}",
                "",
                "---",
                ""
            ])

    return '\n'.join(lines)


def save_results(keyword, topics_list, files_list):
    """保存结果到JSON和Markdown"""
    output = {
        'keyword': keyword,
        'search_time': datetime.now().isoformat(),
        'summary': {
            'total': len(topics_list) + len(files_list),
            'topics_count': len(topics_list),
            'files_count': len(files_list)
        },
        'files': [{k: v for k, v in item.items() if k != 'create_datetime'} for item in files_list],
        'topics': [{k: v for k, v in item.items() if k != 'create_datetime'} for item in topics_list]
    }

    json_file = REPORTS_DIR / f"zsxq_{keyword}.json"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    md_content = format_results(topics_list, files_list, keyword)
    md_file = REPORTS_DIR / f"01_zsxq_{keyword}.md"
    with open(md_file, 'w', encoding='utf-8') as f:
        f.write(md_content)

    return str(json_file), str(md_file)


def search_company(company_name, keyword=None):
    """
    搜索公司信息（供信息搜集员调用）
    """
    keyword = keyword or company_name
    print(f"[ZSXQ] 正在搜索: '{keyword}' ...")

    try:
        results = search_zsxq(keyword, count=20)
    except Exception as e:
        print(f"[ZSXQ] 搜索失败: {e}")
        return {
            'company': company_name,
            'keyword': keyword,
            'success': False,
            'error': str(e)
        }

    if not results.get('succeeded'):
        print(f"[ZSXQ] 搜索失败: {results.get('error_message', '未知错误')}")
        return {
            'company': company_name,
            'keyword': keyword,
            'success': False,
            'error': results.get('error_message', '未知错误')
        }

    topics = results.get('resp_data', {}).get('topics', [])

    if not topics:
        print(f"[ZSXQ] 未找到相关讨论")
        return {
            'company': company_name,
            'keyword': keyword,
            'success': True,
            'total': 0,
            'summary': '未在知识星球找到相关讨论'
        }

    topics_list, files_list = classify_and_sort(topics)
    json_file, md_file = save_results(company_name, topics_list, files_list)
    total = len(topics_list) + len(files_list)

    print(f"[ZSXQ] 找到 {total} 条结果")
    print(f"       - 主题/讨论: {len(topics_list)} 条")
    print(f"       - 文件: {len(files_list)} 条")
    print(f"[ZSXQ] 报告已保存: {md_file}")

    recent_topics = topics_list[:5] if topics_list else []
    summary_parts = [
        f"知识星球中关于'{company_name}'的讨论情况:",
        f"- 共找到 {total} 条相关讨论",
        f"- 主题/讨论: {len(topics_list)} 条，文件: {len(files_list)} 条",
        f"- 最新讨论时间: {topics_list[0]['create_time'] if topics_list else 'N/A'}",
        "",
        "近期热门讨论:"
    ]

    for i, t in enumerate(recent_topics, 1):
        summary_parts.append(f"{i}. [{t['group']}] {t['title'][:40]}... ({t['create_time']})")

    return {
        'company': company_name,
        'keyword': keyword,
        'success': True,
        'total': total,
        'topics_count': len(topics_list),
        'files_count': len(files_list),
        'summary': '\n'.join(summary_parts),
        'report_file': md_file,
        'data_file': json_file
    }


class ZSXQSearcher:
    """
    简化版 ZSXQSearcher，供 integration.py 使用。
    基于底层 search_zsxq 函数封装，提供异步接口。
    """

    def __init__(self, cookie_file=None):
        self.cookie_file = cookie_file
        self.groups = []
        self._cookie_data = None

    async def __aenter__(self):
        try:
            from .auth import COOKIE_FILE
            cf = Path(self.cookie_file) if self.cookie_file else COOKIE_FILE
            if cf.exists():
                with open(cf, "r", encoding="utf-8") as f:
                    self._cookie_data = json.load(f)
        except Exception:
            pass
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    async def login(self):
        """检查是否已登录（cookie 是否存在）"""
        return self._cookie_data is not None

    async def search_all(self, keyword, days=90, max_results_per_group=30):
        """
        搜索所有星球（简化版，不区分星球，直接全局搜索）
        返回适配 SearchResult 格式的字典
        """
        result = search_zsxq(keyword, count=max_results_per_group)
        if not result.get('succeeded'):
            return {}

        topics = result.get('resp_data', {}).get('topics', [])
        if not topics:
            return {}

        # 按星球分组
        groups = {}
        for item in topics:
            group = item.get('group', {})
            gid = group.get('group_id', 'unknown')
            gname = group.get('name', '未知星球')
            if gid not in groups:
                groups[gid] = {'name': gname, 'topics': []}
            groups[gid]['topics'].append(item)

        # 构建兼容 integration.py 的返回结构
        return {
            gid: {
                'total_count': len(gdata['topics']),
                'topics': gdata['topics']
            }
            for gid, gdata in groups.items()
        }
