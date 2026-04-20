#!/usr/bin/env python3
"""
知识星球工具演示脚本
展示如何在信息搜集员中使用知识星球信息

运行方式:
    python -m zsxq.demo
"""
import asyncio
import json
from datetime import datetime, timedelta

from .integration import ZSXQInfoCollector


def mock_search_result(company_name):
    """生成模拟搜索结果（无需真实登录，用于展示系统功能）"""
    return {
        "company": company_name,
        "search_time": datetime.now().isoformat(),
        "time_range": "最近90天",
        "total_results": 15,
        "groups_covered": 3,
        "results_by_group": {
            "价值投资圈": [
                {
                    "title": f"{company_name} 2026年一季报点评",
                    "author": "分析师A",
                    "create_time": "2026-04-10",
                    "likes": 45,
                    "comments": 12,
                    "content_preview": "一季度营收增长超预期，毛利率提升明显..."
                },
                {
                    "title": f"聊聊 {company_name} 的竞争格局",
                    "author": "投资人B",
                    "create_time": "2026-03-28",
                    "likes": 32,
                    "comments": 8,
                    "content_preview": "从产业链角度看，公司在细分领域具有较强定价权..."
                }
            ],
            "行业研究": [
                {
                    "title": f"{company_name} 所在行业跟踪",
                    "author": "研究员C",
                    "create_time": "2026-04-05",
                    "likes": 28,
                    "comments": 5,
                    "content_preview": "行业景气度持续上行，龙头企业受益明显..."
                }
            ],
            "投资笔记": [
                {
                    "title": f"我的 {company_name} 持仓思考",
                    "author": "散户D",
                    "create_time": "2026-03-15",
                    "likes": 18,
                    "comments": 3,
                    "content_preview": "持有半年，目前浮盈15%，考虑加仓..."
                }
            ]
        },
        "summary": f"知识星球中关于'{company_name}'的讨论较为活跃，近期有多条高质量分析。",
        "key_insights": [
            "一季度业绩超预期引发热议",
            "行业景气度被普遍看好",
            "部分投资者已开始获利了结"
        ],
        "sentiment": "positive"
    }


async def demo_company_search():
    """演示搜索公司信息"""
    print("=" * 60)
    print("演示: 在知识星球搜索公司信息")
    print("=" * 60)

    company = "贵州茅台"

    async with ZSXQInfoCollector() as collector:
        print(f"\n正在搜索: {company}")
        print("这需要几秒钟时间...\n")

        results = await collector.search_company(company)

        if "error" in results:
            print(f"错误: {results['error']}")
            print("\n可能原因:")
            print("  1. 未登录知识星球 - 运行: python scripts/zsxq/login.py")
            print("  2. Cookie 已过期 - 重新登录")
            print("\n以下展示模拟数据:")
            results = mock_search_result(company)

        # 打印结果摘要
        print("-" * 60)
        print("搜索结果摘要:")
        print("-" * 60)
        print(results.get("summary", "无摘要"))

        print("\n" + "-" * 60)
        print("关键洞察:")
        print("-" * 60)
        for insight in results.get("key_insights", []):
            print(f"  • {insight}")

        print("\n" + "-" * 60)
        print(f"覆盖星球: {results.get('groups_covered', 0)} 个")
        print(f"相关主题: {results.get('total_results', 0)} 条")
        print("-" * 60)

        # 生成完整报告
        output_file = f"demo_{company}_zsxq_report.md"
        report = collector.generate_report(results, output_file)
        print(f"\n完整报告已保存: {output_file}")


def show_usage():
    """显示使用说明"""
    print("""
知识星球信息检索工具 - 使用说明
================================

1. 首次使用 - 登录
   python scripts/zsxq/login.py

2. 搜索公司信息（命令行）
   python -m zsxq.cli "公司名称"

3. 在 Python 代码中使用

   from zsxq import search_company

   result = search_company("贵州茅台")
   print(result["summary"])

4. 集成到信息搜集员
   参考 agents/info_collector_v2.md

================================
""")


async def main():
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--help":
        show_usage()
        return

    show_usage()

    try:
        await demo_company_search()
    except Exception as e:
        print(f"\n演示出错: {e}")
        print("\n可能的原因:")
        print("1. 未登录知识星球 - 运行: python scripts/zsxq/login.py")
        print("2. Cookie 已过期 - 重新登录")
        print("3. 网络连接问题")


if __name__ == "__main__":
    asyncio.run(main())
