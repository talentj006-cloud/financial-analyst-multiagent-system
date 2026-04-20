#!/usr/bin/env python3
"""
智能新闻筛选器
"""
from datetime import datetime
from typing import List, Dict, Set

class IntelligentNewsFilter:
    def __init__(self, company_name: str, stock_code: str, business_desc: str = ""):
        self.company_name = company_name
        self.stock_code = stock_code
        self.business_desc = business_desc
        self.keywords = self._extract_keywords()

    def _extract_keywords(self) -> Set[str]:
        keywords = set()
        keywords.add(self.company_name)
        keywords.add(self.stock_code)
        
        if self.business_desc:
            all_keywords = ["PCB", "电路板", "电子", "半导体", "特斯拉", "AI", "算力", "服务器"]
            for kw in all_keywords:
                if kw in self.business_desc or kw.lower() in self.business_desc.lower():
                    keywords.add(kw)
        
        return {kw.lower() for kw in keywords if kw}

    def calculate_relevance_score(self, news: Dict) -> float:
        title = news.get("title", "").lower()
        content = news.get("content", "").lower()
        score = 0.0

        if self.company_name.lower() in title or self.company_name.lower() in content:
            score += 10.0
        if self.stock_code.lower() in title or self.stock_code.lower() in content:
            score += 8.0

        for keyword in self.keywords:
            if keyword in title:
                score += 3.0
            if keyword in content:
                score += 1.5

        return max(0, score)

    def calculate_time_score(self, publish_time: str) -> float:
        try:
            formats = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d"]
            dt = None
            for fmt in formats:
                try:
                    dt = datetime.strptime(publish_time.split()[0], fmt.split()[0])
                    break
                except:
                    continue

            if dt is None:
                return 0.0

            delta = datetime.now() - dt
            if delta.days <= 1:
                return 10.0
            elif delta.days <= 3:
                return 8.0
            elif delta.days <= 7:
                return 6.0
            elif delta.days <= 14:
                return 4.0
            else:
                return 2.0
        except:
            return 0.0

    def filter_and_rank_news(self, news_list: List[Dict], top_n: int = 10) -> List[Dict]:
        for news in news_list:
            relevance_score = self.calculate_relevance_score(news)
            time_score = self.calculate_time_score(news.get("publish_time", ""))
            news["relevance_score"] = relevance_score
            news["time_score"] = time_score
            news["total_score"] = relevance_score * 0.6 + time_score * 0.4
            news["matched_keywords"] = self._find_matched_keywords(news)

        filtered_news = [n for n in news_list if n["relevance_score"] >= 2.0]
        sorted_news = sorted(filtered_news, key=lambda x: x["total_score"], reverse=True)
        return sorted_news[:top_n]

    def _find_matched_keywords(self, news: Dict) -> List[str]:
        title = news.get("title", "").lower()
        content = news.get("content", "").lower()
        full_text = title + " " + content
        matched = [kw for kw in self.keywords if kw in full_text]
        return matched[:5]

    def generate_keyword_report(self) -> Dict:
        categories = {
            "公司相关": [],
            "股票代码": [],
            "业务相关": [],
            "行业关键词": [],
            "客户/产品": [],
        }

        for kw in self.keywords:
            if self.company_name.lower() in kw:
                categories["公司相关"].append(kw)
            elif self.stock_code.lower() in kw:
                categories["股票代码"].append(kw)
            elif kw in ["pcb", "电路板"]:
                categories["业务相关"].append(kw)
            elif kw in ["电子", "半导体"]:
                categories["行业关键词"].append(kw)
            else:
                categories["客户/产品"].append(kw)

        filtered_categories = {k: v for k, v in categories.items() if v}

        return {
            "company_keywords": [kw for kw in self.keywords if len(kw) > 1],
            "total_keywords_count": len(self.keywords),
            "keyword_categories": filtered_categories
        }
