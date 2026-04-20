#!/usr/bin/env python3
"""
财务分析师工具 - 基于真实财报数据分析
"""
import akshare as ak
import pandas as pd
import numpy as np
from datetime import datetime
import json
import os

REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")


class FinancialAnalyzer:
    """财务分析师 - 基于真实财报数据"""
    
    def __init__(self, stock_code):
        self.stock_code = stock_code
        self.stock_name = ""
        self.data = {}
        self.risks = []
        self.metrics = {}
        
    def analyze(self):
        """执行完整分析"""
        print(f"[财务分析师] 分析 {self.stock_code}...")
        
        try:
            # 获取数据
            info = ak.stock_individual_info_em(symbol=self.stock_code)
            self.stock_name = info[info['item']=='股票简称']['value'].values[0]
            
            # 主要财务指标
            fin = ak.stock_financial_analysis_indicator(symbol=self.stock_code)
            latest = fin.iloc[0]
            
            # 估值
            val = ak.stock_value_em(symbol=self.stock_code)
            val_latest = val.iloc[0]
            
            # 关键指标
            self.metrics = {
                'ROE': float(latest.get('净资产收益率', 0)),
                'ROA': float(latest.get('总资产收益率', 0)),
                'gross_margin': float(latest.get('销售毛利率', 0)),
                'net_margin': float(latest.get('销售净利率', 0)),
                'PE': float(val_latest.get('市盈率-动态', 0)),
                'PB': float(val_latest.get('市净率', 0)),
                'market_cap': float(val_latest.get('总市值', 0)) / 1e8,  # 亿元
            }
            
            # 风险识别
            if self.metrics['ROE'] < 8:
                self.risks.append(f"ROE仅{self.metrics['ROE']:.1f}%，盈利能力偏弱")
            if self.metrics['PE'] > 50:
                self.risks.append(f"PE(TTM){self.metrics['PE']:.1f}倍，估值偏贵")
            elif self.metrics['PE'] < 0:
                self.risks.append("公司亏损，PE为负")
            if self.metrics['PB'] > 5:
                self.risks.append(f"PB{self.metrics['PB']:.1f}倍，可能存在泡沫")
            
            print(f"[财务分析师] 完成: {self.stock_name}")
            return self._generate_report()
            
        except Exception as e:
            print(f"[财务分析师] 失败: {e}")
            return None
    
    def _generate_report(self):
        """生成报告"""
        lines = [
            f"# 财务分析报告 - {self.stock_name}({self.stock_code})",
            "",
            f"**分析时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## 1. 关键财务指标",
            "",
            "| 指标 | 数值 | 评价 |",
            "|------|------|------|",
            f"| ROE(净资产收益率) | {self.metrics['ROE']:.2f}% | {'良好' if self.metrics['ROE'] > 15 else '一般' if self.metrics['ROE'] > 8 else '偏弱'} |",
            f"| ROA(总资产收益率) | {self.metrics['ROA']:.2f}% | {'良好' if self.metrics['ROA'] > 5 else '一般'} |",
            f"| 毛利率 | {self.metrics['gross_margin']:.2f}% | {'高' if self.metrics['gross_margin'] > 30 else '中' if self.metrics['gross_margin'] > 20 else '低'} |",
            f"| 净利率 | {self.metrics['net_margin']:.2f}% | - |",
            "",
            "## 2. 估值分析",
            "",
            f"- **总市值**: {self.metrics['market_cap']:.2f}亿元",
            f"- **PE(TTM)**: {self.metrics['PE']:.2f}倍 {'(偏高)' if self.metrics['PE'] > 30 else '(合理)' if self.metrics['PE'] > 0 else '(亏损)'}",
            f"- **PB**: {self.metrics['PB']:.2f}倍 {'(偏高)' if self.metrics['PB'] > 3 else '(合理)'}",
            "",
            "## 3. 财务风险评估",
            "",
        ]
        
        if self.risks:
            lines.append("**发现的风险点**:")
            for risk in self.risks:
                lines.append(f"- ⚠️ {risk}")
        else:
            lines.append("✅ 未发现明显财务风险")
        
        lines.extend([
            "",
            "## 4. 综合评价",
            "",
            "**财务状况**: ",
        ])
        
        # 综合评价
        if len(self.risks) == 0:
            lines.append("财务状况良好，估值合理，可重点关注")
        elif len(self.risks) <= 2:
            lines.append("财务状况总体健康，但需关注上述风险点")
        else:
            lines.append("存在一定财务风险，建议谨慎")
        
        lines.append("")
        lines.append("*报告由财务分析师基于真实财报数据生成*")
        
        report = '\n'.join(lines)
        
        # 保存
        md_file = f"{REPORTS_DIR}/03_financial_report.md"
        os.makedirs(REPORTS_DIR, exist_ok=True)
        with open(md_file, 'w', encoding='utf-8') as f:
            f.write(report)
        
        return report


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python financial_analyzer.py <股票代码>")
        print("示例: python financial_analyzer.py 603920")
        sys.exit(1)
    
    analyzer = FinancialAnalyzer(sys.argv[1])
    report = analyzer.analyze()
    if report:
        print("\n" + "="*60)
        print(report[:1000])
        print("...")
