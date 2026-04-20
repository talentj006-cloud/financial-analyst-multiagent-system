#!/usr/bin/env python3
"""
金融分析师多Agent系统 - 启动脚本

使用方法:
    python run_analysis.py --company "贵州茅台" --code "600519.SH"
    python run_analysis.py --company "Apple" --code "AAPL" --market "US"
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# 系统配置
AGENTS = {
    "info_collector": {
        "name": "信息搜集员",
        "model": "sonnet",
        "priority": 0,
        "config": "agents/info_collector.md"
    },
    "macro_analyst": {
        "name": "宏观分析师",
        "model": "sonnet",
        "priority": 1,
        "depends_on": ["info_collector"],
        "config": "agents/macro_analyst.md"
    },
    "industry_analyst": {
        "name": "行业分析师",
        "model": "sonnet",
        "priority": 1,
        "depends_on": ["info_collector"],
        "config": "agents/industry_analyst.md"
    },
    "financial_analyst": {
        "name": "财务分析师",
        "model": "opus",
        "priority": 1,
        "depends_on": ["info_collector"],
        "config": "agents/financial_analyst.md"
    },
    "trader": {
        "name": "交易员",
        "model": "sonnet",
        "priority": 2,
        "depends_on": ["macro_analyst", "industry_analyst", "financial_analyst"],
        "config": "agents/trader.md"
    },
    "risk_controller": {
        "name": "风险控制师",
        "model": "opus",
        "priority": 2,
        "depends_on": ["macro_analyst", "industry_analyst", "financial_analyst"],
        "config": "agents/risk_controller.md"
    },
    "orchestrator": {
        "name": "投资决策者",
        "model": "opus",
        "priority": 0,
        "config": "agents/orchestrator.md"
    }
}


def create_analysis_session(company: str, code: str, market: str = "CN") -> dict:
    """创建新的分析会话"""
    session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = Path(f"reports/{session_id}_{company}")
    session_dir.mkdir(parents=True, exist_ok=True)
    
    session = {
        "session_id": session_id,
        "company": company,
        "code": code,
        "market": market,
        "created_at": datetime.now().isoformat(),
        "status": "initialized",
        "reports_dir": str(session_dir),
        "agents_status": {},
        "final_decision": None
    }
    
    # 保存会话信息
    with open(session_dir / "session.json", "w", encoding="utf-8") as f:
        json.dump(session, f, ensure_ascii=False, indent=2)
    
    return session


def print_system_info():
    """打印系统信息"""
    print("=" * 60)
    print("   金融分析师多Agent系统 v1.0")
    print("=" * 60)
    print("\n系统组成:")
    for key, agent in AGENTS.items():
        if key != "orchestrator":
            deps = f" (依赖: {', '.join(agent.get('depends_on', []))})" if "depends_on" in agent else ""
            print(f"  • {agent['name']:<12} [{agent['model']}] P{agent['priority']}{deps}")
    print("\n工作流:")
    print("  Phase 1: 信息搜集")
    print("  Phase 2: 宏观/行业/财务 并行分析")
    print("  Phase 3: 交易员 + 风险控制 并行决策")
    print("  Phase 4: 生成最终投资报告")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="金融分析师多Agent系统")
    parser.add_argument("--company", required=True, help="公司名称")
    parser.add_argument("--code", required=True, help="股票代码")
    parser.add_argument("--market", default="CN", choices=["CN", "HK", "US"], help="市场 (CN=中国, HK=香港, US=美国)")
    parser.add_argument("--list-agents", action="store_true", help="列出所有Agent配置")
    
    args = parser.parse_args()
    
    if args.list_agents:
        print(json.dumps(AGENTS, ensure_ascii=False, indent=2))
        return
    
    print_system_info()
    
    # 创建分析会话
    session = create_analysis_session(args.company, args.code, args.market)
    
    print(f"\n📊 开始分析: {args.company} ({args.code})")
    print(f"📁 报告目录: {session['reports_dir']}")
    print(f"🆔 会话ID: {session['session_id']}")
    print("\n" + "=" * 60)
    print("⚠️  注意: 这是一个配置模板，需要通过主协调器(Orchestrator)")
    print("   使用Agent Teams功能来实际执行各Agent任务。")
    print("=" * 60)
    
    # 输出启动指令
    print("\n📋 请执行以下操作启动多Agent分析:")
    print(f"""
1. 启动主协调器，使用以下Prompt:

   "启动金融分析师多Agent系统，分析公司: {args.company} ({args.code})
   
   Phase 1: 启动信息搜集员，搜集{args.company}的全网信息
   Phase 2: 并行启动宏观分析师、行业分析师、财务分析师
   Phase 3: 并行启动交易员和风险控制师
   Phase 4: 整合所有报告，生成最终投资决策
   
   报告保存目录: {session['reports_dir']}"

2. 各Agent配置参考:
   - 信息搜集员: agents/info_collector.md
   - 宏观分析师: agents/macro_analyst.md
   - 行业分析师: agents/industry_analyst.md
   - 财务分析师: agents/financial_analyst.md
   - 交易员: agents/trader.md
   - 风险控制师: agents/risk_controller.md
   - 主协调器: agents/orchestrator.md
""")


if __name__ == "__main__":
    main()
