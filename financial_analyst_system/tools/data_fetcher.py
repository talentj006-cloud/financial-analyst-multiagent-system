#!/usr/bin/env python3
"""
统一数据获取模块 - 多Agent投资分析系统
功能：
1. 优先使用AKShare可用接口获取A股数据
2. 对AKShare失效的数据，使用Playwright网页抓取作为降级方案
3. 输出标准化的数据报告

改进点：
- 增加了健壮的重试机制（随机延迟）
- 修复了公司概况和股东数据的解析逻辑
- 当一个数据源失败时，尝试使用备用数据源
"""

import json
import os
import time
import random
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import asyncio

import akshare as ak
import pandas as pd


REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")


def retry_with_delay(func, max_retries=3, base_delay=2.0):
    """带随机延迟的重试机制"""
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                delay = base_delay * (2 ** attempt) + random.uniform(0, 2)
                time.sleep(delay)
            return func()
        except Exception as e:
            if attempt == max_retries - 1:
                raise e


class DataFetcher:
    """A股数据统一获取器"""
    
    def __init__(self, stock_code: str, stock_name: str = ""):
        self.stock_code = stock_code
        self.stock_name = stock_name
        self.data = {
            "meta": {
                "stock_code": stock_code,
                "stock_name": stock_name,
                "fetch_time": datetime.now().isoformat(),
            },
            "sources": {},
            "errors": []
        }
    
    def _record(self, key: str, value: Any, source: str):
        self.data[key] = value
        self.data["sources"][key] = source
    
    def _error(self, key: str, source: str, error: str):
        self.data["errors"].append({
            "key": key,
            "source": source,
            "error": error,
            "time": datetime.now().isoformat()
        })
    
    def _get_market_prefix(self) -> str:
        """根据股票代码判断市场前缀"""
        if self.stock_code.startswith("6"):
            return "sh"
        elif self.stock_code.startswith(("0", "3", "2")):
            return "sz"
        elif self.stock_code.startswith("8") or self.stock_code.startswith("4"):
            return "bj"
        return "sz"

    def _get_eastmoney_prefix(self) -> str:
        """获取东方财富 F10 页面使用的市场前缀（大写）"""
        if self.stock_code.startswith("6"):
            return "SH"
        return "SZ"

    # ============ 1. 公司概况 ============
    def fetch_company_profile(self):
        """获取公司概况"""
        try:
            df = retry_with_delay(lambda: ak.stock_profile_cninfo(symbol=self.stock_code))
            if df is not None and not df.empty:
                # stock_profile_cninfo returns (1, N) DataFrame
                record = df.iloc[0].to_dict()
                self._record("company_profile", record, "akshare.stock_profile_cninfo")
                if "公司名称" in record and record["公司名称"]:
                    self.stock_name = record["公司名称"]
                    self.data["meta"]["stock_name"] = self.stock_name
                return record
        except Exception as e:
            self._error("company_profile", "akshare.stock_profile_cninfo", str(e))
        return None
    
    # ============ 2. K线数据 ============
    def fetch_kline(self, start_date: str = None, end_date: str = None):
        """获取日线K线数据"""
        if end_date is None:
            end_date = datetime.now().strftime("%Y%m%d")
        if start_date is None:
            start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
        
        try:
            df = retry_with_delay(
                lambda: ak.stock_zh_a_hist(
                    symbol=self.stock_code, 
                    period="daily", 
                    start_date=start_date, 
                    end_date=end_date, 
                    adjust="qfq"
                ),
                max_retries=3,
                base_delay=3.0
            )
            if df is not None and not df.empty:
                self._record("kline_daily", df.to_dict("records"), "akshare.stock_zh_a_hist")
                return df
        except Exception as e:
            self._error("kline_daily", "akshare.stock_zh_a_hist", str(e))
        return None
    
    # ============ 3. 资金流向（同时作为K线的备用数据源） ============
    def fetch_fund_flow(self):
        """获取资金流向"""
        try:
            market = self._get_market_prefix()
            df = retry_with_delay(
                lambda: ak.stock_individual_fund_flow(stock=self.stock_code, market=market),
                max_retries=3,
                base_delay=2.0
            )
            if df is not None and not df.empty:
                self._record("fund_flow", df.tail(120).to_dict("records"), "akshare.stock_individual_fund_flow")
                
                # 如果K线缺失，用资金流向生成简易K线
                if "kline_daily" not in self.data:
                    kline_from_fund = []
                    for _, row in df.tail(120).iterrows():
                        kline_from_fund.append({
                            "日期": row["日期"],
                            "股票代码": self.stock_code,
                            "开盘": None,
                            "收盘": row["收盘价"],
                            "最高": None,
                            "最低": None,
                            "成交量": None,
                            "成交额": None,
                            "振幅": None,
                            "涨跌幅": row["涨跌幅"],
                            "涨跌额": None,
                            "换手率": None,
                        })
                    self._record("kline_daily", kline_from_fund, "akshare.stock_individual_fund_flow(kline_backup)")
                return df
        except Exception as e:
            self._error("fund_flow", "akshare.stock_individual_fund_flow", str(e))
        return None
    
    # ============ 4. 业绩预报/快报 ============
    def fetch_yjbb(self, year_quarter: str):
        """获取业绩预报（year_quarter 如 20241231, 20250331）"""
        key = f"yjbb_{year_quarter}"
        try:
            df = retry_with_delay(
                lambda: ak.stock_yjbb_em(date=year_quarter),
                max_retries=2,
                base_delay=2.0
            )
            if df is not None:
                shiyun = df[df["股票代码"] == self.stock_code]
                if not shiyun.empty:
                    record = shiyun.iloc[0].to_dict()
                    self._record(key, record, f"akshare.stock_yjbb_em_{year_quarter}")
                    return record
        except Exception as e:
            self._error(key, f"akshare.stock_yjbb_em_{year_quarter}", str(e))
        return None
    
    def fetch_yjkb(self, year_quarter: str):
        """获取业绩快报（year_quarter 如 20241231, 20250331）"""
        key = f"yjkb_{year_quarter}"
        try:
            df = retry_with_delay(
                lambda: ak.stock_yjkb_em(date=year_quarter),
                max_retries=2,
                base_delay=2.0
            )
            if df is not None:
                shiyun = df[df["股票代码"] == self.stock_code]
                if not shiyun.empty:
                    record = shiyun.iloc[0].to_dict()
                    self._record(key, record, f"akshare.stock_yjkb_em_{year_quarter}")
                    return record
        except Exception as e:
            self._error(key, f"akshare.stock_yjkb_em_{year_quarter}", str(e))
        return None
    
    # ============ 5. 财务摘要 ============
    def fetch_financial_abstract(self):
        """获取财务摘要（历史完整数据）"""
        try:
            df = retry_with_delay(
                lambda: ak.stock_financial_abstract(symbol=self.stock_code),
                max_retries=2,
                base_delay=2.0
            )
            if df is not None and not df.empty:
                result = {}
                for _, row in df.iterrows():
                    indicator = row['指标']
                    values = {}
                    for col in df.columns:
                        if col not in ['选项', '指标'] and pd.notna(row[col]):
                            values[col] = row[col]
                    result[indicator] = values
                self._record("financial_abstract", result, "akshare.stock_financial_abstract")
                return result
        except Exception as e:
            self._error("financial_abstract", "akshare.stock_financial_abstract", str(e))
        return None
    
    # ============ 6. 资产负债表（新浪财经） ============
    def fetch_balance_sheet_sina(self):
        """获取资产负债表"""
        try:
            df = retry_with_delay(
                lambda: ak.stock_financial_report_sina(stock=self.stock_code),
                max_retries=2,
                base_delay=2.0
            )
            if df is not None and not df.empty:
                key_cols = ['报告日', '货币资金', '应收票据及应收账款', '应收账款', '应收票据', 
                           '存货', '流动资产合计', '固定资产', '资产总计', '流动负债合计',
                           '负债合计', '所有者权益合计', '股东权益合计', '归属于母公司股东权益合计']
                available_cols = [c for c in key_cols if c in df.columns]
                self._record("balance_sheet", df[available_cols].head(10).to_dict("records"), 
                           "akshare.stock_financial_report_sina")
                return df[available_cols]
        except Exception as e:
            self._error("balance_sheet", "akshare.stock_financial_report_sina", str(e))
        return None
    
    # ============ 7. 龙虎榜 ============
    def fetch_lhb(self):
        """获取龙虎榜数据"""
        try:
            df = retry_with_delay(
                lambda: ak.stock_lhb_detail_daily_sina(),
                max_retries=2,
                base_delay=2.0
            )
            if df is not None:
                shiyun = df[df['股票代码'] == self.stock_code]
                records = shiyun.to_dict("records")
                self._record("lhb", records, "akshare.stock_lhb_detail_daily_sina")
                return shiyun
        except Exception as e:
            self._error("lhb", "akshare.stock_lhb_detail_daily_sina", str(e))
        return None
    
    # ============ 8. Playwright抓取股东人数/十大股东 ============
    async def fetch_shareholder_data_with_playwright(self):
        """使用Playwright抓取东方财富F10股东数据"""
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    context = await browser.new_context(
                        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
                    )
                    page = await context.new_page()

                    market_prefix = self._get_eastmoney_prefix()
                    url = f"https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/Index?type=web&code={market_prefix}{self.stock_code}"
                    await page.goto(url, wait_until="networkidle", timeout=30000)
                    await page.wait_for_timeout(3000)

                    # 一次性获取所有 table 元素
                    all_tables = await page.locator("table").all()

                    # 提取股东人数
                    shareholder_num = {}
                    try:
                        if len(all_tables) > 0:
                            rows = await all_tables[0].locator("tr").all()
                            for row in rows:
                                cells = await row.locator("td, th").all_inner_texts()
                                if len(cells) >= 2 and cells[0]:
                                    shareholder_num[cells[0]] = cells[1:]
                    except Exception as e:
                        print(f"    ⚠️  股东人数提取失败: {e}")

                    # 提取十大流通股东
                    top10_holders = []
                    try:
                        for table in all_tables:
                            header_text = await table.locator("tr").first.inner_text()
                            if "名次" in header_text and "股东名称" in header_text and "持股数" in header_text:
                                rows = await table.locator("tr").all()
                                for row in rows[1:]:
                                    cells = await row.locator("td, th").all_inner_texts()
                                    if len(cells) >= 4 and cells[0].strip():
                                        rank = cells[0].strip()
                                        name = cells[1].strip() if len(cells) > 1 else ""
                                        if rank and name and name != "合计" and not rank.startswith("20"):
                                            top10_holders.append({
                                                "rank": rank,
                                                "name": name,
                                                "type": cells[2].strip() if len(cells) > 2 else "",
                                                "shares": cells[3].strip() if len(cells) > 3 else "",
                                                "ratio": cells[4].strip() if len(cells) > 4 else "",
                                                "change": cells[5].strip() if len(cells) > 5 else "",
                                            })
                                break
                    except Exception as e:
                        print(f"    ⚠️  十大股东提取失败: {e}")

                    # 提取机构持仓
                    institutional_holding = []
                    try:
                        for table in all_tables:
                            header_text = await table.locator("tr").first.inner_text()
                            if "机构类型" in header_text and "持仓家数" in header_text and "持仓股数" in header_text:
                                rows = await table.locator("tr").all()
                                for row in rows[1:]:
                                    cells = await row.locator("td, th").all_inner_texts()
                                    if len(cells) >= 4 and cells[0].strip() and cells[0].strip() != "机构类型":
                                        institutional_holding.append({
                                            "type": cells[0].strip(),
                                            "holder_count": cells[1].strip() if len(cells) > 1 else "",
                                            "shares": cells[2].strip() if len(cells) > 2 else "",
                                            "circulating_ratio": cells[3].strip() if len(cells) > 3 else "",
                                            "total_ratio": cells[4].strip() if len(cells) > 4 else "",
                                        })
                                break
                    except Exception as e:
                        print(f"    ⚠️  机构持仓提取失败: {e}")

                    result = {
                        "shareholder_num": shareholder_num,
                        "top10_holders": top10_holders,
                        "institutional_holding": institutional_holding
                    }
                    self._record("shareholder_data", result, "playwright.eastmoney_f10")
                    return result
                finally:
                    await browser.close()
        except Exception as e:
            self._error("shareholder_data", "playwright.eastmoney_f10", str(e))
        return None
    
    def _get_report_periods(self) -> list:
        """根据当前日期动态计算应获取的财报期数"""
        now = datetime.now()
        year = now.year
        month = now.month
        periods = []
        
        # 年度报告：如果当前是4月或之后，上一年年报应已披露
        if month >= 4:
            periods.append(f"{year}0331")      # 当年一季报
            periods.append(f"{year-1}1231")    # 上一年年报
            periods.append(f"{year-1}0930")    # 上一年三季报
            periods.append(f"{year-2}1231")    # 前两年年报（历史对比）
        else:
            periods.append(f"{year-1}1231")    # 上一年年报
            periods.append(f"{year-1}0930")    # 上一年三季报
            periods.append(f"{year-1}0630")    # 上一年半年报
            periods.append(f"{year-2}1231")    # 前两年年报
        return periods

    # ============ 批量获取所有数据 ============
    def fetch_all(self):
        """批量获取所有AKShare可用数据"""
        print(f"[DataFetcher] 开始获取 {self.stock_code} 的数据...")
        
        self.fetch_company_profile()
        self.fetch_kline()
        self.fetch_fund_flow()  # fund_flow also acts as kline backup
        
        # 动态获取最近可用的业绩预报/快报
        for period in self._get_report_periods():
            self.fetch_yjbb(period)
            self.fetch_yjkb(period)
        
        self.fetch_financial_abstract()
        self.fetch_balance_sheet_sina()
        self.fetch_lhb()
        
        print(f"[DataFetcher] AKShare数据获取完成，共 {len(self.data['sources'])} 项")
        if self.data["errors"]:
            print(f"[DataFetcher] 失败项: {len(self.data['errors'])}")
            for err in self.data["errors"]:
                print(f"  - {err['key']}: {err['error'][:80]}")
        
        return self.data
    
    async def fetch_all_with_playwright(self):
        """获取所有数据，包括Playwright补充数据"""
        # 在 executor 中运行同步阻塞的 fetch_all，避免阻塞事件循环
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self.fetch_all)
        await self.fetch_shareholder_data_with_playwright()
        return self.data
    
    # ============ 生成标准化报告 ============
    def generate_report(self) -> str:
        """生成Markdown格式的数据摘要报告"""
        lines = []
        lines.append(f"# 数据摘要报告 - {self.stock_name or self.stock_code} ({self.stock_code})")
        lines.append(f"**采集时间**: {self.data['meta']['fetch_time']}")
        lines.append("")
        
        # 1. 公司概况
        if "company_profile" in self.data:
            lines.append("## 1. 公司概况")
            profile = self.data["company_profile"]
            for k, v in list(profile.items())[:20]:
                if pd.notna(v):
                    lines.append(f"- **{k}**: {v}")
            lines.append("")
        
        # 2. 最新行情
        if "kline_daily" in self.data and self.data["kline_daily"]:
            latest = self.data["kline_daily"][-1]
            lines.append("## 2. 最新行情")
            lines.append(f"- **日期**: {latest.get('日期')}")
            if latest.get('收盘') is not None:
                lines.append(f"- **收盘价**: {latest.get('收盘')} 元")
            if latest.get('开盘') is not None:
                lines.append(f"- **开盘价**: {latest.get('开盘')} 元")
            if latest.get('最高') is not None:
                lines.append(f"- **最高价**: {latest.get('最高')} 元")
            if latest.get('最低') is not None:
                lines.append(f"- **最低价**: {latest.get('最低')} 元")
            if latest.get('涨跌幅') is not None:
                lines.append(f"- **涨跌幅**: {latest.get('涨跌幅')} %")
            if latest.get('成交量') is not None:
                lines.append(f"- **成交量**: {latest.get('成交量')} 手")
            if latest.get('成交额') is not None:
                lines.append(f"- **成交额**: {latest.get('成交额')} 元")
            if latest.get('换手率') is not None:
                lines.append(f"- **换手率**: {latest.get('换手率')} %")
            lines.append("")
        
        # 3. 业绩数据
        yjbb_keys = [k for k in self.data.keys() if k.startswith("yjbb_") or k.startswith("yjkb_")]
        if yjbb_keys:
            lines.append("## 3. 业绩数据")
            for key in sorted(yjbb_keys):
                period = key.split("_")[-1]
                period_label = f"{period[:4]}年报" if period.endswith("1231") else \
                               f"{period[:4]}年一季报" if period.endswith("0331") else \
                               f"{period[:4]}年半年报" if period.endswith("0630") else \
                               f"{period[:4]}年三季报" if period.endswith("0930") else period
                lines.append(f"### {period_label}")
                record = self.data[key]
                for k in ['营业总收入-营业总收入', '营业总收入-同比增长', '净利润-净利润', '净利润-同比增长', 
                         '每股收益', '净资产收益率', '销售毛利率', '每股经营现金流量']:
                    if k in record:
                        lines.append(f"- **{k}**: {record[k]}")
                lines.append("")
        
        # 4. 最新财务指标
        if "financial_abstract" in self.data:
            lines.append("## 4. 最新财务指标")
            fa = self.data["financial_abstract"]
            latest_period = None
            for indicator, values in fa.items():
                if values:
                    latest_period = sorted(values.keys())[-1]
                    break
            
            if latest_period:
                lines.append(f"**报告期**: {latest_period}")
                key_indicators = ['营业总收入', '归母净利润', '毛利率', '销售净利率', '净资产收益率(ROE)', 
                                '资产负债率', '流动比率', '速动比率', '应收账款周转率', '存货周转率',
                                '总资产周转率', '每股净资产', '基本每股收益']
                for ind in key_indicators:
                    if ind in fa and latest_period in fa[ind]:
                        lines.append(f"- **{ind}**: {fa[ind][latest_period]}")
                
                # 计算PE/PB
                if "kline_daily" in self.data and self.data["kline_daily"]:
                    close_price = self.data["kline_daily"][-1].get("收盘")
                    if close_price and "基本每股收益" in fa and latest_period in fa["基本每股收益"]:
                        eps = fa["基本每股收益"][latest_period]
                        try:
                            eps_val = float(eps)
                        except (ValueError, TypeError):
                            eps_val = 0
                        if eps_val > 0:
                            # 判断报告期类型，正确年化EPS
                            period_str = str(latest_period)
                            if len(period_str) == 8:
                                month = int(period_str[4:6])
                                if month == 3:  # 一季报
                                    annualized_eps = eps_val * 4
                                    pe_label = f"动态PE(基于{latest_period} EPS年化)"
                                elif month == 6:  # 半年报
                                    annualized_eps = eps_val * 2
                                    pe_label = f"动态PE(基于{latest_period} EPS年化)"
                                elif month == 9:  # 三季报
                                    annualized_eps = eps_val * (4/3)
                                    pe_label = f"动态PE(基于{latest_period} EPS年化)"
                                elif month == 12:  # 年报
                                    annualized_eps = eps_val
                                    pe_label = f"PE(TTM,基于{latest_period})"
                                else:
                                    annualized_eps = eps_val
                                    pe_label = f"PE(基于{latest_period})"
                                pe = round(float(close_price) / annualized_eps, 2)
                                lines.append(f"- **{pe_label}**: {pe}")
                    if close_price and "每股净资产" in fa and latest_period in fa["每股净资产"]:
                        bvps = fa["每股净资产"][latest_period]
                        try:
                            bvps_val = float(bvps)
                        except (ValueError, TypeError):
                            bvps_val = 0
                        if bvps_val > 0:
                            pb = round(float(close_price) / bvps_val, 2)
                            lines.append(f"- **PB(基于{latest_period} BVPS)**: {pb}")
            lines.append("")
        
        # 5. 资金流向
        if "fund_flow" in self.data and self.data["fund_flow"]:
            lines.append("## 5. 最近10日资金流向")
            flows = self.data["fund_flow"][-10:]
            lines.append("| 日期 | 收盘价 | 涨跌幅 | 主力净流入(万元) | 主力净流入占比 |")
            lines.append("|------|--------|--------|-----------------|---------------|")
            for f in flows:
                ze = f.get('主力净流入-净额', 0)
                if isinstance(ze, (int, float)):
                    ze = round(ze / 10000, 2)
                lines.append(f"| {f.get('日期')} | {f.get('收盘价')} | {f.get('涨跌幅')}% | {ze} | {f.get('主力净流入-净占比')}% |")
            lines.append("")
        
        # 6. 股东数据
        if "shareholder_data" in self.data:
            lines.append("## 6. 股东数据")
            sh = self.data["shareholder_data"]
            if "shareholder_num" in sh and sh["shareholder_num"]:
                lines.append("### 股东人数变化")
                for k, v in list(sh["shareholder_num"].items())[:5]:
                    if k:
                        lines.append(f"- **{k}**: {v}")
            if "top10_holders" in sh and sh["top10_holders"]:
                lines.append("### 十大流通股东")
                lines.append("| 排名 | 股东名称 | 类型 | 持股数 | 占比 | 变动 |")
                lines.append("|------|---------|------|--------|------|------|")
                for h in sh["top10_holders"][:10]:
                    lines.append(f"| {h['rank']} | {h['name']} | {h['type']} | {h['shares']} | {h['ratio']} | {h['change']} |")
            if "institutional_holding" in sh and sh["institutional_holding"]:
                lines.append("### 机构持仓")
                lines.append("| 机构类型 | 持仓家数 | 持仓股数 | 占流通股比例 | 占总股本比例 |")
                lines.append("|----------|---------|---------|-------------|-------------|")
                for h in sh["institutional_holding"][:10]:
                    lines.append(f"| {h['type']} | {h['holder_count']} | {h['shares']} | {h['circulating_ratio']} | {h['total_ratio']} |")
            lines.append("")
        
        # 7. 龙虎榜
        if "lhb" in self.data:
            lines.append("## 7. 龙虎榜数据")
            if self.data["lhb"]:
                for item in self.data["lhb"]:
                    lines.append(f"- {item.get('日期', 'N/A')}: {item.get('指标', 'N/A')}")
            else:
                lines.append("- 近期无龙虎榜数据")
            lines.append("")
        
        # 8. 资产负债表
        if "balance_sheet" in self.data:
            lines.append("## 8. 资产负债表（新浪财经）")
            bs = self.data["balance_sheet"]
            if bs:
                df = pd.DataFrame(bs)
                lines.append(df.to_markdown(index=False))
            lines.append("")
        
        # 9. 数据缺口
        if self.data["errors"]:
            lines.append("## 9. 数据获取失败项")
            for err in self.data["errors"]:
                lines.append(f"- **{err['key']}** ({err['source']}): {err['error']}")
            lines.append("")
        
        return "\n".join(lines)
    
    def save(self, filename: str = None, output_dir: str = None):
        """保存JSON和Markdown报告

        Args:
            filename: 文件名前缀（不含目录和扩展名）
            output_dir: 自定义输出目录，默认为全局 REPORTS_DIR
        """
        if filename is None:
            filename = f"{self.stock_code}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        target_dir = output_dir or REPORTS_DIR
        json_path = os.path.join(target_dir, f"data_{filename}.json")
        md_path = os.path.join(target_dir, f"data_{filename}.md")

        os.makedirs(target_dir, exist_ok=True)
        
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2, default=str)
        
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(self.generate_report())
        
        print(f"[DataFetcher] 报告已保存: {json_path}, {md_path}")
        return json_path, md_path


async def main():
    fetcher = DataFetcher("603920", "世运电路")
    await fetcher.fetch_all_with_playwright()
    json_path, md_path = fetcher.save("世运电路_v2")
    print(f"\n✅ 数据获取完成")
    print(f"JSON: {json_path}")
    print(f"Markdown: {md_path}")


if __name__ == "__main__":
    asyncio.run(main())
