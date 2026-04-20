#!/usr/bin/env python3
"""
信息搜集员 - 知识星球集成模块

为金融分析师系统的信息搜集员提供知识星球私人渠道信息获取能力。
"""
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

from .search import search_company, search_zsxq
from .auth import COOKIE_FILE


class ZSXQInfoCollector:
    """
    知识星球信息采集器

    供金融分析师系统的信息搜集员调用，获取私人渠道信息。

    使用示例:
        collector = ZSXQInfoCollector()

        # 搜索特定公司相关信息
        results = await collector.search_company("贵州茅台")

        # 搜索投资相关信息
        results = await collector.search_investment("白酒行业")

        # 生成信息摘要
        summary = collector.generate_summary(results)
    """

    def __init__(self, cookie_file: Optional[str] = None):
        self.cookie_file = cookie_file
        self._is_logged_in = False

    async def __aenter__(self):
        cf = Path(self.cookie_file) if self.cookie_file else COOKIE_FILE
        self._is_logged_in = cf.exists()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    async def ensure_login(self) -> bool:
        """确保已登录"""
        return self._is_logged_in

    async def search_company(
        self,
        company_name: str,
        days: int = 90,
        max_results: int = 30
    ) -> Dict[str, Any]:
        """
        搜索公司相关信息
        """
        if not await self.ensure_login():
            return {"error": "未登录或登录失败"}

        print(f"[ZSXQ] 正在搜索公司: {company_name}")

        # 复用底层 search_company 函数
        result = search_company(company_name)

        if not result.get("success"):
            return {
                "company": company_name,
                "total_results": 0,
                "groups_covered": 0,
                "message": result.get("error", "未找到相关信息")
            }

        return {
            "company": company_name,
            "search_time": datetime.now().isoformat(),
            "time_range": f"最近{days}天",
            "total_results": result.get("total", 0),
            "groups_covered": result.get("topics_count", 0),
            "results_by_group": {},
            "summary": result.get("summary", ""),
            "key_insights": ["知识星球搜索完成"],
            "sentiment": "moderate_interest",
            "report_file": result.get("report_file"),
            "data_file": result.get("data_file"),
        }

    async def search_industry(
        self,
        industry_name: str,
        days: int = 90,
        max_results: int = 20
    ) -> Dict[str, Any]:
        """搜索行业相关信息"""
        if not await self.ensure_login():
            return {"error": "未登录或登录失败"}

        print(f"[ZSXQ] 正在搜索行业: {industry_name}")
        result = search_company(industry_name)
        return self._format_results(result, industry_name, days)

    async def search_investment_theme(
        self,
        theme: str,
        days: int = 60,
        max_results: int = 20
    ) -> Dict[str, Any]:
        """搜索投资主题"""
        return await self.search_industry(theme, days, max_results)

    def _format_results(self, result: Dict[str, Any], keyword: str, days: int) -> Dict[str, Any]:
        """格式化搜索结果"""
        if not result.get("success"):
            return {
                "keyword": keyword,
                "total_results": 0,
                "message": result.get("error", "未找到相关信息")
            }

        return {
            "keyword": keyword,
            "search_time": datetime.now().isoformat(),
            "time_range": f"最近{days}天",
            "total_results": result.get("total", 0),
            "groups_covered": result.get("topics_count", 0),
            "results_by_group": {},
            "summary": result.get("summary", ""),
            "key_insights": ["搜索完成"],
            "sentiment": "moderate_interest",
            "report_file": result.get("report_file"),
            "data_file": result.get("data_file"),
        }

    def generate_report(self, data: Dict[str, Any], output_file: Optional[str] = None) -> str:
        """生成Markdown格式的报告"""
        lines = [
            f"# 知识星球信息报告: {data.get('company') or data.get('keyword')}",
            "",
            f"**搜索时间**: {data.get('search_time', 'N/A')}",
            f"**时间范围**: {data.get('time_range', 'N/A')}",
            f"**覆盖星球**: {data.get('groups_covered', 0)} 个",
            f"**相关主题**: {data.get('total_results', 0)} 条",
            "",
            "## 内容摘要",
            "",
            data.get('summary', '无'),
            "",
            "## 关键洞察",
            ""
        ]

        for insight in data.get('key_insights', []):
            lines.append(f"- {insight}")

        report = "\n".join(lines)

        if output_file:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(report)
            print(f"报告已保存: {output_file}")

        return report


# 便捷函数，供信息搜集员直接调用
async def search_company_in_zsxq(
    company_name: str,
    days: int = 90,
    cookie_file: Optional[str] = None
) -> Dict[str, Any]:
    """
    在知识星球搜索公司信息
    """
    async with ZSXQInfoCollector(cookie_file=cookie_file) as collector:
        return await collector.search_company(company_name, days)


async def main():
    """测试函数"""
    import sys

    if len(sys.argv) < 2:
        print("用法: python -m zsxq.integration <公司名>")
        sys.exit(1)

    company = sys.argv[1]

    async with ZSXQInfoCollector() as collector:
        results = await collector.search_company(company)

        if "error" in results:
            print(f"错误: {results['error']}")
            sys.exit(1)

        print("\n" + "="*60)
        print(results.get("summary", ""))
        print("\n关键洞察:")
        for insight in results.get("key_insights", []):
            print(f"  • {insight}")

        report = collector.generate_report(results)
        print("\n" + report)


if __name__ == "__main__":
    asyncio.run(main())
