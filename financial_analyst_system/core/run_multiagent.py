#!/usr/bin/env python3
"""
金融分析师多Agent系统 v2.0 - 主控脚本
投资决策者 / Orchestrator

改进点：
1. 集成 data_fetcher.py 作为统一数据获取入口
2. 支持 AGENT_METADATA 元数据解析
3. 支持 REQUEST_INFO 反馈循环
4. 全局状态管理
5. 可插拔的 LLM Agent 执行层

使用方法:
    python run_multiagent.py --company "世运电路" --code "603920"
"""
import argparse
import asyncio
import json
import os
import re

import numpy as np
import pandas as pd
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

# 添加tools目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent / 'tools'))

from zsxq.search import search_company
from data_fetcher import DataFetcher, retry_with_delay

# 配置
BASE_DIR = Path(__file__).parent.parent
AGENTS_DIR = BASE_DIR / 'agents'
REPORTS_DIR = BASE_DIR / 'reports'

# Agent 定义（按 v2.0 Skill 文档）
AGENTS_CONFIG = {
    "info_collector": {
        "skill_file": "info_collector_skill.md",
        "output_name": "01_info_collector_report.md",
    },
    "macro_analyst": {
        "skill_file": "macro_analyst_skill_v2.md",
        "output_name": "02_macro_analyst_report.md",
    },
    "industry_analyst": {
        "skill_file": "industry_analyst_skill.md",
        "output_name": "03_industry_analyst_report.md",
    },
    "financial_analyst": {
        "skill_file": "financial_analyst_skill.md",
        "output_name": "04_financial_analyst_report.md",
    },
    "trader": {
        "skill_file": "trader_skill.md",
        "output_name": "05_trader_report.md",
    },
    "risk_controller": {
        "skill_file": "risk_controller_skill.md",
        "output_name": "06_risk_controller_report.md",
    },
    "orchestrator": {
        "skill_file": "orchestrator_skill.md",
        "output_name": "07_final_decision.md",
    },
    "evaluator": {
        "skill_file": "evaluator_skill.md",
        "output_name": "08_evaluation_report.md",
    },
}


def print_header(title):
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80 + "\n")


def print_section(title):
    print(f"\n{'─' * 80}")
    print(f"  {title}")
    print(f"{'─' * 80}\n")


def parse_agent_metadata(report_text: str) -> Optional[Dict]:
    """从报告末尾解析 AGENT_METADATA 块"""
    pattern = r"## AGENT_METADATA\s*```json\s*(.*?)\s*```"
    match = re.search(pattern, report_text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
    return None


def strip_metadata(report_text: str) -> str:
    """移除 AGENT_METADATA 块，返回纯报告内容"""
    pattern = r"\n?## AGENT_METADATA\s*```json\s*.*?\s*```"
    return re.sub(pattern, "", report_text, flags=re.DOTALL).strip()


class AgentRunner:
    """
    Agent 执行器的抽象基类。
    子类可以覆盖 execute() 方法来接入真实的 LLM（如 Claude、OpenAI、Kimi 等）。
    """
    def __init__(self, agent_name: str, skill_content: str):
        self.agent_name = agent_name
        self.skill_content = skill_content
    
    async def execute(self, prompt: str) -> str:
        """
        执行 Agent 分析任务，返回完整的 Markdown 报告（含 AGENT_METADATA）。
        子类必须实现此方法。
        """
        raise NotImplementedError(
            f"AgentRunner.execute() must be overridden to use real LLM. "
            f"Agent: {self.agent_name}"
        )


try:
    from openai import AsyncOpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False


class KimiAgentRunner(AgentRunner):
    """
    使用 Moonshot AI (Kimi) 作为 LLM 后端。
    需要环境变量 MOONSHOT_API_KEY。
    """
    def __init__(self, agent_name: str, skill_content: str, model: str = "kimi-latest"):
        super().__init__(agent_name, skill_content)
        if not OPENAI_AVAILABLE:
            raise RuntimeError("openai package is required for KimiAgentRunner. Run: pip install openai")
        api_key = os.environ.get("MOONSHOT_API_KEY")
        if not api_key:
            raise RuntimeError("Environment variable MOONSHOT_API_KEY is required for KimiAgentRunner")
        self.client = AsyncOpenAI(api_key=api_key, base_url="https://api.kimi.com/coding/v1")
        self.model = model

    async def execute(self, prompt: str) -> str:
        """
        执行 Agent 分析任务，支持 Kimi 内置 $web_search 工具。
        当 Kimi 判断需要联网搜索时，会自动触发 tool_calls，
        我们只需将参数原样传回，Kimi 会在服务端执行搜索。
        """
        max_retries = 3
        last_error = None

        # 内置搜索工具声明
        tools = [
            {
                "type": "builtin_function",
                "function": {"name": "$web_search"},
            }
        ]

        for attempt in range(max_retries):
            try:
                messages = [
                    {"role": "system", "content": self.skill_content},
                    {"role": "user", "content": prompt}
                ]

                # 主调用
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.3,
                    max_tokens=16000,
                    timeout=300,
                    tools=tools,
                )
                if not response.choices:
                    raise RuntimeError(f"LLM returned empty choices for agent {self.agent_name}")

                choice = response.choices[0]

                # Tool-use loop: 处理 Kimi 内置搜索工具调用
                while choice.finish_reason == "tool_calls":
                    print(f"    🔍 {self.agent_name} 触发 Kimi 内置搜索 ($web_search)...")

                    # 将 assistant message（含 tool_calls）转换为 dict 加入上下文
                    msg = choice.message
                    assistant_msg = {
                        "role": msg.role,
                        "content": msg.content or "",
                    }
                    if msg.tool_calls:
                        assistant_msg["tool_calls"] = [
                            {
                                "id": tc.id,
                                "type": tc.type,
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                }
                            }
                            for tc in msg.tool_calls
                        ]
                    messages.append(assistant_msg)

                    # 处理每个 tool_call
                    for tool_call in msg.tool_calls:
                        tool_call_name = tool_call.function.name
                        if tool_call_name == "$web_search":
                            # Kimi 内置搜索：原样返回参数，由 Kimi 服务端执行搜索
                            tool_result = json.loads(tool_call.function.arguments)
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "name": tool_call_name,
                                "content": json.dumps(tool_result),
                            })
                        else:
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "name": tool_call_name,
                                "content": json.dumps({"error": f"Unknown tool: {tool_call_name}"}),
                            })

                    # 再次调用 API，让 Kimi 基于搜索结果生成回复
                    response = await self.client.chat.completions.create(
                        model=self.model,
                        messages=messages,
                        temperature=0.3,
                        max_tokens=16000,
                        timeout=300,
                        tools=tools,
                    )
                    if not response.choices:
                        raise RuntimeError(f"LLM returned empty choices after tool_calls for agent {self.agent_name}")
                    choice = response.choices[0]

                # 正常完成
                if choice.finish_reason == "stop":
                    content = choice.message.content
                    if not content:
                        raise RuntimeError(f"LLM returned empty content for agent {self.agent_name}")
                    return content
                else:
                    raise RuntimeError(f"LLM unexpected finish_reason: {choice.finish_reason}")

            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    wait = 2 ** (attempt + 1)
                    print(f"    ⚠️  {self.agent_name} LLM 调用失败 (attempt {attempt+1}): {e}, {wait}s后重试...")
                    await asyncio.sleep(wait)
        raise RuntimeError(f"LLM调用失败，已重试{max_retries}次: {last_error}")


class FileFallbackAgentRunner(AgentRunner):
    """
    手动模式：只生成 prompt 文件，等待用户手动将 LLM 输出保存为报告文件。
    """
    async def execute(self, prompt: str) -> str:
        raise NotImplementedError(
            "No LLM backend configured. "
            "Please subclass AgentRunner and implement execute() with your LLM client, "
            "or run with --manual to generate prompts only."
        )


class Orchestrator:
    """
    投资决策者 / 主协调器 v2.0
    """
    
    def __gen_id(self):
        return datetime.now().strftime("%Y%m%d_%H%M%S")
    
    def __init__(self, company_name: str, stock_code: str, agent_runner_class=None, session_id: str = None):
        self.company = company_name
        self.stock_code = stock_code
        self.session_id = session_id or self.__gen_id()
        self.session_dir = REPORTS_DIR / f"{self.session_id}_{company_name}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        
        # 信息存储目录
        self.raw_dir = self.session_dir / "raw_data"
        self.processed_dir = self.session_dir / "processed"
        self.raw_dir.mkdir(exist_ok=True)
        self.processed_dir.mkdir(exist_ok=True)
        
        # 全局状态
        self.global_state: Dict[str, Any] = {
            "target_company": company_name,
            "stock_code": stock_code,
            "request_time": datetime.now().isoformat(),
            "current_phase": "PENDING",
            "agents": {},
            "data_fetcher_report": None,
            "zsxq_report": None,
            "pending_queries": [],  # REQUEST_INFO 队列
            "decision": None,
            "final_report": None,
        }
        
        # Agent 执行器类（可插拔）
        self.agent_runner_class = agent_runner_class or FileFallbackAgentRunner
        
        # 缓存已加载的 skill 内容
        self._skills: Dict[str, str] = {}
        
        print_header("🏦 金融分析师多Agent系统 v2.0 - 投资决策")
        print(f"📊 目标公司: {company_name} ({stock_code})")
        print(f"🆔 会话ID: {self.session_id}")
        print(f"📁 报告目录: {self.session_dir}")
        if self._is_manual_mode():
            print("⚙️  运行模式: 手动 (生成 Prompt 文件，不调用 LLM)")
        else:
            print(f"⚙️  运行模式: 自动 (LLM: {self.agent_runner_class.__name__})")
        
        # 如果传入了已有 session_id，尝试恢复状态
        if session_id:
            if self.load_global_state():
                print("🔄 已加载已有会话状态，将启用断点续跑模式")
            else:
                print("⚠️  未找到对应会话状态文件，将从头开始执行")
        
        self._init_dashboard()
    
    def _init_dashboard(self):
        """初始化监控 HTML 并打开浏览器"""
        try:
            from generate_dashboard import generate_html
            dashboard_path = self.session_dir / "dashboard.html"
            html_content = generate_html(self.company, self.stock_code, self.session_id, self.session_dir, current_phase="PENDING")
            with open(dashboard_path, 'w', encoding='utf-8') as f:
                f.write(html_content)
            print(f"🌐 监控仪表板已生成: {dashboard_path}")
            self._open_dashboard(str(dashboard_path))
        except Exception as e:
            print(f"⚠️  监控仪表板初始化失败: {e}")

    def _update_dashboard(self, current_phase=""):
        """更新监控 HTML"""
        try:
            from generate_dashboard import generate_html
            dashboard_path = self.session_dir / "dashboard.html"
            html_content = generate_html(self.company, self.stock_code, self.session_id, self.session_dir, current_phase=current_phase)
            with open(dashboard_path, 'w', encoding='utf-8') as f:
                f.write(html_content)
        except Exception as e:
            print(f"⚠️  更新监控仪表板失败: {e}")

    def _open_dashboard(self, path: str):
        try:
            import platform
            system = platform.system()
            if system == 'Darwin':
                os.system(f'open "{path}"')
            elif system == 'Windows':
                os.system(f'start "" "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
            print(f"🌐 已自动打开监控仪表板")
        except Exception as e:
            print(f"⚠️  自动打开仪表板失败: {e}")
    
    def _is_manual_mode(self) -> bool:
        return issubclass(self.agent_runner_class, FileFallbackAgentRunner)
    
    def load_global_state(self) -> bool:
        """尝试加载已有的全局状态"""
        state_path = self.session_dir / "_global_state.json"
        if state_path.exists():
            with open(state_path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            # 合并：保留新版本可能新增的 key
            for key in self.global_state:
                if key not in loaded:
                    loaded[key] = self.global_state[key]
            self.global_state = loaded
            return True
        return False

    def _save_global_state(self):
        """持久化全局状态到磁盘（每阶段结束时调用）"""
        state_path = self.session_dir / "_global_state.json"
        def json_default(obj):
            if isinstance(obj, (datetime, pd.Timestamp)):
                return obj.isoformat()
            if hasattr(obj, "isoformat"):
                return obj.isoformat()
            if isinstance(obj, (np.integer,)):
                return int(obj)
            if isinstance(obj, (np.floating,)):
                return float(obj)
            if isinstance(obj, np.ndarray):
                return obj.tolist()
            if isinstance(obj, (np.bool_,)):
                return bool(obj)
            if pd.isna(obj):
                return None
            return str(obj)
        try:
            with open(state_path, 'w', encoding='utf-8') as f:
                json.dump(self.global_state, f, ensure_ascii=False, indent=2, default=json_default)
        except Exception as e:
            print(f"⚠️  保存全局状态失败: {e}")
    
    def _load_skill(self, agent_name: str) -> str:
        """加载 Agent 的 Skill 文档"""
        if agent_name in self._skills:
            return self._skills[agent_name]
        
        config = AGENTS_CONFIG.get(agent_name)
        if not config:
            raise ValueError(f"Unknown agent: {agent_name}")
        
        skill_path = AGENTS_DIR / config["skill_file"]
        if not skill_path.exists():
            raise FileNotFoundError(f"Skill file not found: {skill_path}")
        
        with open(skill_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        self._skills[agent_name] = content
        return content
    
    def _save_report(self, agent_name: str, report_text: str) -> Path:
        """保存 Agent 报告到会话目录"""
        config = AGENTS_CONFIG[agent_name]
        report_path = self.session_dir / config["output_name"]
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(report_text)
        return report_path
    
    def _read_report(self, agent_name: str) -> Optional[str]:
        """读取已保存的 Agent 报告"""
        config = AGENTS_CONFIG[agent_name]
        report_path = self.session_dir / config["output_name"]
        if report_path.exists():
            with open(report_path, 'r', encoding='utf-8') as f:
                return f.read()
        return None
    
    async def _run_agent(self, agent_name: str, prompt: str, max_info_rounds: int = 3) -> Tuple[str, Dict]:
        """
        运行单个 Agent，支持 REQUEST_INFO 反馈循环。
        返回: (完整报告文本, 解析后的 metadata)
        """
        skill = self._load_skill(agent_name)
        runner = self.agent_runner_class(agent_name, skill)
        
        # 初始状态
        self.global_state["agents"][agent_name] = {
            "status": "RUNNING",
            "round": 0,
            "output_file": None,
        }
        
        current_prompt = prompt
        report_text = ""
        metadata = None
        
        for round_num in range(max_info_rounds + 1):
            self.global_state["agents"][agent_name]["round"] = round_num
            
            # 执行 Agent
            print(f"  🔄 {agent_name} 运行中... (round {round_num})")
            report_text = await runner.execute(current_prompt)
            
            # 解析 metadata
            metadata = parse_agent_metadata(report_text)
            if metadata is None:
                # 如果没有 metadata，补一个默认的
                metadata = {
                    "agent_name": agent_name,
                    "status": "COMPLETED",
                    "action": None,
                    "requests": [],
                    "confidence": "medium",
                    "summary": ""
                }
            
            # 检查是否需要补充信息
            action = metadata.get("action")
            requests = metadata.get("requests", [])
            
            if action == "REQUEST_INFO" and requests and round_num < max_info_rounds:
                self.global_state["agents"][agent_name]["status"] = "WAITING_FOR_INFO"
                
                # 处理补充信息请求
                supplemental_context = await self._handle_info_requests(requests)
                
                # 将补充信息追加到 prompt
                current_prompt = current_prompt + "\n\n---\n\n【补充信息】\n" + supplemental_context
                
                # 更新 metadata 状态后重新运行
                continue
            
            # 正常完成
            self.global_state["agents"][agent_name]["status"] = "COMPLETED"
            break
        
        # 保存报告
        report_path = self._save_report(agent_name, report_text)
        self.global_state["agents"][agent_name]["output_file"] = str(report_path)
        
        # 实时更新监控仪表板
        self._update_dashboard(self.global_state.get("current_phase", ""))
        
        return report_text, metadata
    
    async def _handle_info_requests(self, requests: List[Dict]) -> str:
        """
        处理 Agent 发起的 REQUEST_INFO。
        优先使用 DataFetcher 缓存，其次使用知识星球缓存。
        注意：当前 Kimi LLM 已内置 $web_search 联网搜索能力，
        分析师在分析过程中若需要补充信息，Kimi 会自动触发搜索。
        此处的 REQUEST_INFO 主要用于获取本地结构化数据。
        """
        # 中文请求关键词到 DataFetcher 数据 key 的映射
        CN_TO_KEY_MAP = {
            "财报": ["financial_abstract", "balance_sheet"],
            "资产负债表": ["balance_sheet"],
            "利润表": ["financial_abstract"],
            "现金流量表": ["financial_abstract"],
            "K线": ["kline_daily"],
            "资金流向": ["fund_flow"],
            "龙虎榜": ["lhb"],
            "股东人数": ["shareholder_data"],
            "十大股东": ["shareholder_data"],
            "财务指标": ["financial_abstract"],
            "PE": ["financial_abstract", "kline_daily"],
            "PB": ["financial_abstract", "kline_daily"],
            "业绩": ["yjbb_", "yjkb_"],  # 前缀匹配
        }

        results = []

        for req in requests:
            request_id = req.get("request_id", "unknown")
            agent_name = req.get("agent_name", "unknown")
            query_context = req.get("query_context", "")
            data_items = req.get("data_items", [])

            print(f"    📡 处理信息请求 [{request_id}] from {agent_name}: {query_context}")

            fetched_items = []
            unfetched_items = []

            for item in data_items:
                item_name = item.get("item", "")
                item_fetched = False

                # 1. 通过映射表查找 DataFetcher 缓存
                if self.global_state.get("data_fetcher_raw"):
                    df_data = self.global_state["data_fetcher_raw"]
                    matched_keys = set()
                    for cn_kw, data_keys in CN_TO_KEY_MAP.items():
                        if cn_kw in item_name:
                            for dk in data_keys:
                                if dk.endswith("_"):
                                    matched_keys.update(k for k in df_data if k.startswith(dk))
                                elif dk in df_data:
                                    matched_keys.add(dk)

                    for key in matched_keys:
                        if key in ["meta", "sources", "errors"]:
                            continue
                        try:
                            data_str = json.dumps(df_data[key], ensure_ascii=False, indent=2, default=str)
                            if len(data_str) > 2000:
                                data_str = data_str[:2000].rsplit('\n', 1)[0] + "\n... (已截断)"
                            results.append(f"### {item_name} — {key} (来自 DataFetcher)\n```json\n{data_str}\n```")
                            item_fetched = True
                        except (TypeError, ValueError):
                            pass

                # 2. 知识星球类需求
                if not item_fetched and any(kw in item_name for kw in ["知识星球", "星球讨论"]):
                    if self.global_state.get("zsxq_raw"):
                        results.append(f"### {item_name} (来自知识星球缓存)\n已有 {self.global_state['zsxq_raw'].get('total', 0)} 条讨论记录。")
                        item_fetched = True

                if item_fetched:
                    fetched_items.append(item_name)
                else:
                    unfetched_items.append(item_name)

            if unfetched_items:
                results.append(
                    f"### {query_context} — 未获取项\n"
                    f"**未获取**: {', '.join(unfetched_items)}\n"
                    f"**原因**: DataFetcher 缓存和知识星球缓存中未找到该数据。\n"
                    f"**注意**: 你当前使用的 Kimi LLM 已内置联网搜索能力（$web_search），"
                    f"可以在分析报告中直接引用搜索获取的最新信息。"
                    f"**建议**: 请基于现有信息继续分析，并在报告中明确标注此数据缺口。"
                )

        return "\n\n".join(results)
    
    # ========================================================================
    # Phase 1: 信息搜集 (InfoCollector + DataFetcher + 知识星球)
    # ========================================================================
    async def phase_1_collect_info(self):
        print_section("Phase 1: 信息搜集 (InfoCollector LLM Agent)")
        self.global_state["current_phase"] = "PHASE_1_INFO_COLLECTION"
        
        report_path = self.session_dir / "01_info_collector_report.md"
        context_path = self.session_dir / "00_info_collector_context.md"
        
        # 断点续跑：新逻辑检查 InfoCollector 报告，旧逻辑检查上下文文件
        if report_path.exists():
            print(f"\n⏭️  检测到已有 InfoCollector 报告，跳过 Phase 1")
            with open(report_path, 'r', encoding='utf-8') as f:
                report_text = f.read()
            # 尝试拆分（如果之前没有拆分过）
            if not any(self.processed_dir.glob("*_full.md")):
                self._split_info_collector_output(report_text)
            # 恢复全局状态
            if not self.global_state.get("data_fetcher_report"):
                df_md = self.session_dir / f"{self.stock_code}_{self.session_id}_data_fetcher_report.md"
                if df_md.exists():
                    self.global_state["data_fetcher_report"] = str(df_md)
            if not self.global_state.get("zsxq_report"):
                zsxq_md = self.session_dir / f"{self.company}_zsxq_report.md"
                if zsxq_md.exists():
                    self.global_state["zsxq_report"] = str(zsxq_md)
            if not self.global_state.get("data_fetcher_raw"):
                df_json_path = REPORTS_DIR / f"data_{self.stock_code}_{self.session_id}.json"
                if df_json_path.exists():
                    try:
                        with open(df_json_path, 'r', encoding='utf-8') as f:
                            self.global_state["data_fetcher_raw"] = json.load(f)
                    except (json.JSONDecodeError, IOError):
                        pass
            return context_path
        
        # 兼容旧会话：如果只有上下文文件，用旧逻辑
        if context_path.exists() and not report_path.exists():
            print(f"\n⏭️  检测到旧版信息搜集上下文，兼容跳过 Phase 1")
            return context_path
        
        # 1.1 统一数据获取 (DataFetcher)
        print("\n[1.1] 启动统一数据获取模块 (DataFetcher)...")
        fetcher = DataFetcher(self.stock_code, self.company)
        await fetcher.fetch_all_with_playwright()
        data_json, data_md = fetcher.save(f"{self.stock_code}_{self.session_id}")
        
        self.global_state["data_fetcher_report"] = str(data_md)
        self.global_state["data_fetcher_raw"] = fetcher.data
        print(f"✅ DataFetcher 完成: {len(fetcher.data.get('sources', {}))} 项数据")
        if fetcher.data.get("errors"):
            print(f"⚠️  失败项: {len(fetcher.data['errors'])}")
        
        # 1.2 知识星球搜索
        print("\n[1.2] 知识星球信息搜集...")
        zsxq_result = search_company(self.company)
        if zsxq_result.get("success"):
            self.global_state["zsxq_report"] = zsxq_result.get("report_file")
            self.global_state["zsxq_raw"] = zsxq_result
            print(f"✅ 知识星球搜集完成: {zsxq_result.get('total', 0)} 条")
        else:
            print(f"⚠️  知识星球搜集失败: {zsxq_result.get('error', '未知错误')}")
        
        # 1.3 保存原始数据到 raw_data/
        print("\n[1.3] 保存原始数据...")
        self._save_raw_data("data_fetcher", fetcher.data)
        self._save_raw_text("data_fetcher_summary", Path(data_md).read_text() if Path(data_md).exists() else "")
        if zsxq_result.get("success"):
            zsxq_data_file = zsxq_result.get("data_file")
            if zsxq_data_file and Path(zsxq_data_file).exists():
                with open(zsxq_data_file, 'r', encoding='utf-8') as f:
                    self._save_raw_data("zsxq", json.load(f))
            zsxq_report_file = zsxq_result.get("report_file")
            if zsxq_report_file and Path(zsxq_report_file).exists():
                with open(zsxq_report_file, 'r', encoding='utf-8') as f:
                    self._save_raw_text("zsxq_full_report", f.read())
        print(f"✅ 原始数据已保存到: {self.raw_dir}")
        
        # 1.4 格式化原始数据并构建 InfoCollector prompt
        print("\n[1.4] 构建 InfoCollector LLM prompt...")
        raw_data_text = self._format_raw_data_for_prompt(fetcher, zsxq_result)
        prompt = self._build_info_collector_prompt(raw_data_text)
        
        if self._is_manual_mode():
            # 手动模式：保存 prompt，等待用户手动运行 LLM
            prompt_path = self.session_dir / "_prompt_info_collector.md"
            with open(prompt_path, 'w', encoding='utf-8') as f:
                f.write(prompt)
            print(f"  📝 InfoCollector prompt 已保存: {prompt_path}")
            print("     请将 LLM 输出保存为: 01_info_collector_report.md")
            # 同时生成旧版上下文作为 fallback
            info_context = self._build_info_collector_context(fetcher, zsxq_result)
            with open(context_path, 'w', encoding='utf-8') as f:
                f.write(info_context)
        else:
            # LLM 模式：调用 InfoCollector Agent
            print("\n🤖 正在通过 LLM 运行 InfoCollector Agent...")
            try:
                report_text, metadata = await self._run_agent("info_collector", prompt)
                print(f"  ✅ InfoCollector 完成 (confidence: {metadata.get('confidence', 'N/A')})")
                
                # 拆分输出到 processed/
                print("\n[1.5] 拆分信息包到 processed/...")
                sections = self._split_info_collector_output(report_text)
                
                # 同时生成统一上下文摘要（兼容旧逻辑）
                info_context = self._build_info_collector_context(fetcher, zsxq_result)
                with open(context_path, 'w', encoding='utf-8') as f:
                    f.write(info_context)
                
            except Exception as e:
                print(f"  ❌ InfoCollector LLM 运行失败: {e}")
                print("  ⚠️  回退到旧版上下文生成模式...")
                info_context = self._build_info_collector_context(fetcher, zsxq_result)
                with open(context_path, 'w', encoding='utf-8') as f:
                    f.write(info_context)
                # 生成空的 processed 文件作为占位
                for section in ["macro", "industry", "financial"]:
                    path = self.processed_dir / f"{section}_full.md"
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(f"<!-- InfoCollector LLM 运行失败，此信息包未生成 -->\n")
        
        print(f"\n✅ Phase 1 完成")
        self._update_dashboard(self.global_state.get("current_phase", ""))
        return context_path
    
    def _build_info_collector_context(self, fetcher: DataFetcher, zsxq_result: Dict) -> str:
        """构建 InfoCollector 的上下文报告，供后续 Agent 使用"""
        lines = [
            f"# 信息搜集上下文 - {self.company} ({self.stock_code})",
            f"**会话ID**: {self.session_id}",
            f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "---",
            "",
        ]
        
        # DataFetcher 摘要
        lines.append("## 1. 公开数据摘要 (DataFetcher)")
        lines.append(f"**报告文件**: {self.global_state.get('data_fetcher_report', 'N/A')}")
        lines.append("")
        
        data = fetcher.data
        if "kline_daily" in data and data["kline_daily"]:
            latest = data["kline_daily"][-1]
            lines.append(f"- **最新收盘价**: {latest.get('收盘', 'N/A')} 元 ({latest.get('日期')})")
        
        # 动态提取最新可用的年报/季报数据
        yjbb_keys = sorted([k for k in data.keys() if k.startswith("yjbb_")])
        if yjbb_keys:
            latest_yjbb_key = yjbb_keys[-1]
            yjbb = data[latest_yjbb_key]
            period_raw = latest_yjbb_key.split("_")[-1]
            period_year = period_raw[:4]
            period_label = f"{period_year}年报" if period_raw.endswith("1231") else \
                           f"{period_year}年一季报" if period_raw.endswith("0331") else \
                           f"{period_year}年半年报" if period_raw.endswith("0630") else \
                           f"{period_year}年三季报" if period_raw.endswith("0930") else period_raw
            lines.append(f"- **{period_label}营收**: {yjbb.get('营业总收入-营业总收入', 'N/A')} 元 (同比 {yjbb.get('营业总收入-同比增长', 'N/A')}%)")
            lines.append(f"- **{period_label}净利润**: {yjbb.get('净利润-净利润', 'N/A')} 元 (同比 {yjbb.get('净利润-同比增长', 'N/A')}%)")
        if "financial_abstract" in data:
            fa = data["financial_abstract"]
            latest_period = None
            for ind, vals in fa.items():
                if vals:
                    latest_period = sorted(vals.keys())[-1]
                    break
            if latest_period:
                lines.append(f"- **最新报告期**: {latest_period}")
                if "净资产收益率(ROE)" in fa and latest_period in fa["净资产收益率(ROE)"]:
                    lines.append(f"- **ROE**: {fa['净资产收益率(ROE)'][latest_period]}%")
                if "资产负债率" in fa and latest_period in fa["资产负债率"]:
                    lines.append(f"- **资产负债率**: {fa['资产负债率'][latest_period]}%")
        lines.append("")
        
        # 知识星球摘要
        lines.append("## 2. 知识星球洞察")
        if zsxq_result.get("success"):
            lines.append(f"**搜索结果**: {zsxq_result.get('total', 0)} 条讨论")
            lines.append(f"**报告文件**: {zsxq_result.get('report_file', 'N/A')}")
            lines.append("")
            lines.append("### 核心摘要")
            lines.append(zsxq_result.get("summary", "无摘要"))
        else:
            lines.append("知识星球搜索失败或无可用的私有洞察。")
        lines.append("")
        
        # 宏观地缘政治摘要（新增）
        lines.append("## 3. 宏观地缘政治摘要")
        lines.append("**注意**：以下为系统自动生成的地缘政治信息摘要模板。在实际分析中，info_collector 必须补充近30天内对全球市场影响最大的地缘政治事件，尤其是美以伊冲突、俄乌局势、中美关系等。")
        lines.append("")
        lines.append("- **美以伊冲突/战争**：[需补充：当前战况、停火/谈判进展、对油价/黄金/航运的具体影响]")
        lines.append("- **俄乌冲突**：[需补充：最新进展、对能源/粮食/欧洲经济的影响]")
        lines.append("- **中美关系**：[需补充：最新关税、制裁、科技封锁动态]")
        lines.append("- **其他重大地缘风险**：[如台海、南海等]")
        lines.append("")
        
        # 数据缺口
        lines.append("## 4. 数据缺口")
        if data.get("errors"):
            for err in data["errors"]:
                lines.append(f"- **{err['key']}**: {err['source']} - {err['error'][:100]}")
        else:
            lines.append("- 无已知数据缺口")
        lines.append("")
        
        lines.append("---")
        lines.append("*本上下文由 InfoCollector + DataFetcher 自动生成*")
        
        return "\n".join(lines)
    
    # ========================================================================
    # 信息存储与格式化工具（v3.0）
    # ========================================================================
    def _save_raw_data(self, name: str, data: Any) -> Path:
        """保存原始数据到 raw_data/ 目录"""
        path = self.raw_dir / f"{name}.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        return path
    
    def _save_raw_text(self, name: str, text: str) -> Path:
        """保存原始文本到 raw_data/ 目录"""
        path = self.raw_dir / f"{name}.md"
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path
    
    def _read_raw_text(self, name: str) -> Optional[str]:
        """读取原始文本"""
        path = self.raw_dir / f"{name}.md"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return f.read()
        return None
    
    def _format_raw_data_for_prompt(self, fetcher: DataFetcher, zsxq_result: Dict) -> str:
        """
        将原始数据格式化为 InfoCollector LLM 可用的 prompt 文本。
        提取关键信息，控制总长度，避免超出 token 限制。
        """
        lines = ["# 原始数据总汇\n"]
        
        # 1. DataFetcher 关键数据摘要
        data = fetcher.data
        lines.append("## 一、公开数据（DataFetcher）\n")
        
        # 公司概况
        if "profile" in data and data["profile"]:
            p = data["profile"]
            lines.append("### 公司概况")
            lines.append(f"- 公司名称: {p.get('公司全称', 'N/A')}")
            lines.append(f"- 所属行业: {p.get('行业分类', 'N/A')}")
            lines.append(f"- 主营业务: {p.get('主营业务', 'N/A')[:200]}")
            lines.append("")
        
        # 最新K线
        if "kline_daily" in data and data["kline_daily"]:
            klines = data["kline_daily"]
            latest = klines[-1]
            lines.append("### 最新股价数据")
            lines.append(f"- 最新收盘价: {latest.get('收盘', 'N/A')} 元")
            lines.append(f"- 日期: {latest.get('日期', 'N/A')}")
            if len(klines) >= 2:
                prev = klines[-2]
                lines.append(f"- 前一日收盘: {prev.get('收盘', 'N/A')} 元")
            lines.append("")
        
        # 最新财报
        yjbb_keys = sorted([k for k in data.keys() if k.startswith("yjbb_")])
        if yjbb_keys:
            latest_yjbb_key = yjbb_keys[-1]
            yjbb = data[latest_yjbb_key]
            period_raw = latest_yjbb_key.split("_")[-1]
            lines.append(f"### 最新业绩 ({period_raw})")
            lines.append(f"- 营业总收入: {yjbb.get('营业总收入-营业总收入', 'N/A')}")
            lines.append(f"- 营收同比增长: {yjbb.get('营业总收入-同比增长', 'N/A')}%")
            lines.append(f"- 净利润: {yjbb.get('净利润-净利润', 'N/A')}")
            lines.append(f"- 净利同比增长: {yjbb.get('净利润-同比增长', 'N/A')}%")
            lines.append("")
        
        # 财务摘要关键指标
        if "financial_abstract" in data:
            fa = data["financial_abstract"]
            latest_period = None
            for ind, vals in fa.items():
                if vals:
                    latest_period = sorted(vals.keys())[-1]
                    break
            if latest_period:
                lines.append(f"### 财务摘要 ({latest_period})")
                key_inds = ["净资产收益率(ROE)", "资产负债率", "销售毛利率", "营业总收入", "净利润"]
                for ind in key_inds:
                    if ind in fa and latest_period in fa[ind]:
                        lines.append(f"- {ind}: {fa[ind][latest_period]}")
                lines.append("")
        
        # 股东数据
        if "shareholder_data" in data and data["shareholder_data"]:
            sh = data["shareholder_data"]
            lines.append("### 股东数据")
            if "股东人数" in sh and sh["股东人数"]:
                latest_sh = sh["股东人数"][-1] if isinstance(sh["股东人数"], list) else None
                if latest_sh:
                    lines.append(f"- 最新股东人数: {latest_sh.get('股东人数', 'N/A')}")
            if "十大股东" in sh and sh["十大股东"]:
                top_holders = sh["十大股东"]
                lines.append(f"- 十大股东合计持股: {top_holders[0].get('合计持股比例', 'N/A') if isinstance(top_holders, list) and top_holders else 'N/A'}")
            lines.append("")
        
        # 资金流向
        if "fund_flow" in data and data["fund_flow"]:
            ff = data["fund_flow"]
            lines.append("### 资金流向（最新）")
            if isinstance(ff, list) and ff:
                latest_ff = ff[-1]
                lines.append(f"- 主力净流入: {latest_ff.get('主力净流入', 'N/A')}")
                lines.append(f"- 超大单净流入: {latest_ff.get('超大单净流入', 'N/A')}")
            lines.append("")
        
        # 数据缺口
        if data.get("errors"):
            lines.append("### 数据获取失败项")
            for err in data["errors"][:5]:
                lines.append(f"- {err['key']}: {err['error'][:80]}")
            lines.append("")
        
        # 2. 知识星球完整内容
        lines.append("## 二、私有渠道信息（知识星球完整内容）\n")
        if zsxq_result.get("success"):
            # 读取完整报告
            report_file = zsxq_result.get("report_file")
            if report_file and Path(report_file).exists():
                with open(report_file, 'r', encoding='utf-8') as f:
                    zsxq_full = f.read()
                # 如果内容太长，保留前 3000 字 + 后 1000 字
                max_len = 4000
                if len(zsxq_full) > max_len:
                    lines.append(zsxq_full[:3000])
                    lines.append("\n... [中间内容省略，共 {} 字] ...\n".format(len(zsxq_full) - 4000))
                    lines.append(zsxq_full[-1000:])
                else:
                    lines.append(zsxq_full)
            else:
                lines.append(zsxq_result.get("summary", "无摘要"))
        else:
            lines.append("知识星球搜索失败或无可用的私有洞察。")
        
        return "\n".join(lines)
    
    def _build_info_collector_prompt(self, raw_data_text: str) -> str:
        """构建 InfoCollector LLM 的 prompt"""
        skill = self._load_skill("info_collector")
        return f"""{skill}

---

## 原始数据

以下是 Orchestrator 已抓取的所有原始数据。请作为信息检索员 LLM Agent，对这些数据进行：
1. 阅读并理解所有原始信息
2. 识别并整合重复信息（同一信息多个来源时保留最权威来源）
3. 过滤低质量、过时、来源不明的信息
4. 对关键信息进行交叉验证和可信度评级
5. 按主题分类整理
6. 生成针对不同分析师的定制化信息包

**原始数据开始**

{raw_data_text}

**原始数据结束**

---

## 任务要求

1. 严格按照 Skill 文档中的 "输出格式（强制）" 生成报告
2. 必须包含 `<!-- BEGIN_SECTION:MACRO -->` ... `<!-- END_SECTION:MACRO -->` 等分章节标签
3. 为行业分析师保留完整的知识星球讨论内容（不过度删减）
4. 为每个信息包标注数据缺口
5. 报告末尾必须包含 AGENT_METADATA 块
"""
    
    def _split_info_collector_output(self, report_text: str) -> Dict[str, str]:
        """
        解析 InfoCollector 的输出，按 XML 风格标签拆分为各分析师专用信息包。
        返回: {"macro": "...", "industry": "...", "financial": "...", "full": "..."}
        """
        sections = {"full": report_text}
        
        for section_name in ["MACRO", "INDUSTRY", "FINANCIAL"]:
            pattern = rf"<!-- BEGIN_SECTION:{section_name} -->(.*?)<!-- END_SECTION:{section_name} -->"
            match = re.search(pattern, report_text, re.DOTALL)
            if match:
                sections[section_name.lower()] = match.group(1).strip()
                # 保存到 processed 目录
                path = self.processed_dir / f"{section_name.lower()}_full.md"
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(match.group(1).strip())
                print(f"  📁 {section_name.lower()}_full.md 已保存")
            else:
                sections[section_name.lower()] = ""
                print(f"  ⚠️  未找到 {section_name} 分节标签")
        
        return sections
    
    def _read_processed_section(self, section_name: str) -> str:
        """读取 processed 目录下的信息包"""
        path = self.processed_dir / f"{section_name}_full.md"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return f.read()
        return ""
    
    # ========================================================================
    # Phase 2: 并行深度分析 (Macro + Industry + Financial)
    # ========================================================================
    async def phase_2_parallel_analysis(self, info_context_path: Path):
        print_section("Phase 2: 并行深度分析")
        self.global_state["current_phase"] = "PHASE_2_PARALLEL_ANALYSIS"
        
        # 断点续跑检查
        agents = ["macro_analyst", "industry_analyst", "financial_analyst"]
        all_exist = all(self._read_report(a) is not None for a in agents)
        if all_exist:
            print("\n⏭️  检测到 Phase 2 所有报告均已存在，跳过")
            return {}
        
        # 读取 InfoCollector 上下文
        with open(info_context_path, 'r', encoding='utf-8') as f:
            info_context = f.read()
        
        # 构建各 Agent 的 prompt（过滤掉已存在的报告）
        prompts = {}
        for agent_name, builder in [
            ("macro_analyst", self._build_macro_prompt),
            ("industry_analyst", self._build_industry_prompt),
            ("financial_analyst", self._build_financial_prompt),
        ]:
            if self._read_report(agent_name) is not None:
                print(f"  ⏭️  {agent_name} 报告已存在，跳过 prompt 生成")
                continue
            prompts[agent_name] = builder(info_context)
        
        if self._is_manual_mode():
            for agent_name, prompt in prompts.items():
                prompt_path = self.session_dir / f"_prompt_{agent_name}.md"
                with open(prompt_path, 'w', encoding='utf-8') as f:
                    f.write(prompt)
                print(f"  📝 {agent_name} prompt 已保存: {prompt_path}")
            print("\n⚠️  注意：当前为手动模式。请使用生成的 _prompt_*.md 文件手动运行各 Agent，")
            print("    或将报告保存为对应文件名后重新调用 Orchestrator 的整合阶段。")
        else:
            # LLM 模式：并行运行
            print("\n🤖 正在通过 LLM 并行运行 Phase 2 Agents...")
            tasks = {
                name: self._run_agent(name, prompt)
                for name, prompt in prompts.items()
            }
            results = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for (agent_name, _), result in zip(tasks.items(), results):
                if isinstance(result, Exception):
                    print(f"  ❌ {agent_name} 运行失败: {result}")
                    self.global_state["agents"][agent_name]["status"] = "FAILED"
                    self.global_state["agents"][agent_name]["error"] = str(result)
                else:
                    report_text, metadata = result
                    print(f"  ✅ {agent_name} 完成 (confidence: {metadata.get('confidence', 'N/A')})")
        
        return prompts
    
    async def phase_2_5_debate(self):
        """Phase 2.5: 财务-行业分析师辩论协商"""
        print_section("Phase 2.5: 财务-行业辩论协商")
        self.global_state["current_phase"] = "PHASE_2_5_DEBATE"
        
        # 断点续跑：如果辩论结果已存在则跳过
        rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
        if rebuttal_path.exists():
            print("\n⏭️  检测到行业分析师回应已存在，跳过辩论环节")
            return True
        
        financial_report = self._read_report("financial_analyst")
        industry_report = self._read_report("industry_analyst")
        
        if not financial_report or not industry_report:
            print("\n⚠️  缺少财务或行业报告，无法启动辩论环节")
            return False
        
        # 检查财务报告是否建议触发辩论
        debate_needed = self._check_debate_trigger(financial_report)
        
        if not debate_needed:
            print("\n✅ 财务分析师与行业分析师未出现重大分歧，跳过辩论环节")
            return False
        
        print(f"\n⚡ 财务分析师对行业预期提出质疑，已生成辩论 prompt")
        
        # 生成给行业分析师的回应 prompt
        debate_prompt = self._build_debate_prompt(financial_report, industry_report)
        prompt_path = self.session_dir / "_debate_prompt_industry.md"
        with open(prompt_path, 'w', encoding='utf-8') as f:
            f.write(debate_prompt)
        print(f"  📝 行业分析师回应 prompt: {prompt_path}")
        print(f"     请将回应保存为: 09_industry_rebuttal.md")
        
        if not self._is_manual_mode():
            # 自动模式：直接调用 runner，不走 _run_agent（避免覆盖原始行业报告）
            print("\n🤖 正在通过 LLM 生成行业分析师回应...")
            try:
                skill = self._load_skill("industry_analyst")
                runner = self.agent_runner_class("industry_analyst_debate", skill)
                report_text = await runner.execute(debate_prompt)
                # 仅保存为回应文件，不覆盖 03_industry_analyst_report.md
                rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
                with open(rebuttal_path, 'w', encoding='utf-8') as f:
                    f.write(report_text)
                print(f"  ✅ 行业分析师回应已生成: {rebuttal_path}")
                return True
            except Exception as e:
                print(f"  ❌ 行业分析师回应生成失败: {e}")
                return False
        
        return True
    
    def _check_debate_trigger(self, financial_report: str) -> bool:
        """检查财务报告是否建议触发辩论"""
        # 优先检查元数据中的 REQUEST_DEBATE（最可靠）
        metadata = parse_agent_metadata(financial_report)
        if metadata and metadata.get("action") == "REQUEST_DEBATE":
            return True
        # 检查显式标记（容错：检查同一行内是否以"是"开头）
        marker = "建议触发与行业分析师的辩论"
        if marker in financial_report:
            after_marker = financial_report.split(marker, 1)[1].split("\n")[0].strip()
            if after_marker.startswith("是") or after_marker.startswith(": 是") or after_marker.startswith("：是"):
                return True
        # 检查是否有明确的多项重大质疑
        verify_marker = "对行业分析师预期的财务验证结果"
        if verify_marker in financial_report:
            section = financial_report.split(verify_marker, 1)[1]
            if "质疑点 2" in section or "质疑点 3" in section:
                return True
        return False
    
    def _build_debate_prompt(self, financial_report: str, industry_report: str) -> str:
        """构建给行业分析师的辩论回应 prompt"""
        # 提取财务质疑部分
        debate_section = ""
        if "对行业分析师预期的财务验证结果" in financial_report:
            parts = financial_report.split("对行业分析师预期的财务验证结果")
            if len(parts) > 1:
                # 截取到下一个一级标题为止
                raw = parts[1]
                next_h1 = raw.find("\n# ")
                if next_h1 != -1:
                    debate_section = raw[:next_h1].strip()
                else:
                    debate_section = raw.strip()
        
        if not debate_section:
            debate_section = "财务分析师对你的增长假设和目标价测算提出了质疑，请认真回应。"
        
        skill = self._load_skill("industry_analyst")
        return f"""{skill}

---

## 辩论回应任务

财务分析师已对你的行业分析报告提出了正式质疑。请你作为行业分析师，针对以下质疑逐条进行专业、数据驱动的回应。

## 你的原报告（节选）

{industry_report[:5000]}

## 财务分析师的质疑

{debate_section}

## 回应要求

1. 在输出模板末尾的"附录：对财务分析师质疑的回应"章节中，逐条回应每一个质疑点
2. 每条回应必须包含：
   - 对质疑的理解复述
   - 你的数据/逻辑反驳或解释
   - 明确说明是否修正原预测（若修正需给出修正后的数字）
3. 若你认为财务分析师的质疑部分成立，请大方承认并修正预测表格和目标价
4. 保持专业风度，对事不对人
5. 报告末尾必须包含 AGENT_METADATA 块（status 为 COMPLETED）
"""
    
    _TIMELINESS_NOTICE = """
【数据时效性强制要求】
- 分析前必须确认所用数据为最新可用数据（财报、公告、行业数据等）。
- 若发现数据过期、缺失或存在明显时效性疑问（如当前时间应已有年报但仅拿到中报），你有权：
  1. 在报告中明确要求 info_collector 补充检索；
  2. 若补充后仍无法获得最新数据，必须在报告正文中显著位置标注 "⚠️ 数据时效性警告"，并在 AGENT_METADATA 的 `complaint` 字段中正式投诉信息收集员未能提供时效性合格的数据。
"""

    def _build_macro_prompt(self, info_context: str) -> str:
        skill = self._load_skill("macro_analyst")
        macro_info = self._read_processed_section("macro")
        if macro_info:
            info_section = f"""## 已搜集信息（宏观分析师专用包）

{macro_info}

---

## 统一信息摘要（供参考）

{info_context}"""
        else:
            info_section = info_context
        return f"""{skill}

---

## 分析任务

请基于以下信息，为目标公司 **{self.company} ({self.stock_code})** 撰写一份专业的宏观分析报告。

## 已搜集信息

{info_section}

{self._TIMELINESS_NOTICE}

## 本次分析强制要求（不可跳过）

### 1. 地缘政治分析必须具体、有针对性
- **不能写"地缘政治紧张但可控"这类空话**。
- 必须具体点名并分析当前正在发生的、对全球市场影响最大的地缘政治事件，**尤其是美以伊冲突/战争**（若正在发生）。
- 必须按模板分析：事件当前状态 → 影响路径（油价/黄金/外资/供应链）→ 对目标公司具体影响 → 可持续性判断。
- 若已搜集信息中完全没有提到美以伊战争或其他当前重大地缘冲突，你必须：
  1. 在报告中指出这一重大信息缺失；
  2. 发起 `REQUEST_INFO` 要求 info_collector 补充最新地缘政治动态；
  3. 若补充后仍缺失，在 `AGENT_METADATA` 中投诉。

### 2. 你有权且必须向 info_collector 发起 REQUEST_INFO
当发现重大宏观信息（地缘冲突、关键政策、最新经济数据）缺失或过期时，**不要猜测，直接发起 REQUEST_INFO**。

### 3. 宏观分析必须下沉到投资影响
不要只描述宏观数据（"PMI 50.2"），必须回答：这对目标公司所在行业、对A股、对投资建议意味着什么？

### 4. 你有权且必须发起 REQUEST_INFO（系统会自动联网搜索）
- 当发现宏观信息（地缘冲突、关键政策、最新经济数据）缺失或过期时，**不要猜测，直接发起 REQUEST_INFO**
- 你当前使用的 Kimi LLM 已内置 `$web_search` 联网搜索工具，分析过程中会自动触发搜索补充信息
- 搜索结果会作为补充信息追加到你的 prompt 中
- 若联网搜索后仍无法获取，再在报告中标注 "数据缺口"

## 输出要求

1. 严格按照 Skill 文档中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块
3. 如果信息不足以支撑某个结论，请明确标注 "数据缺口"
"""
    
    def _build_industry_prompt(self, info_context: str) -> str:
        skill = self._load_skill("industry_analyst")
        industry_info = self._read_processed_section("industry")
        zsxq_full = self._read_raw_text("zsxq_full_report") or ""
        if industry_info or zsxq_full:
            parts = []
            if industry_info:
                parts.append(f"## 已搜集信息（行业分析师专用包）\n\n{industry_info}")
            if zsxq_full:
                parts.append(f"## 知识星球完整讨论内容\n\n{zsxq_full}")
            parts.append(f"## 统一信息摘要（供参考）\n\n{info_context}")
            info_section = "\n\n---\n\n".join(parts)
        else:
            info_section = info_context
        return f"""{skill}

---

## 分析任务

请基于以下信息，为目标公司 **{self.company} ({self.stock_code})** 撰写一份专业的行业分析报告。

## 已搜集信息

{info_section}

{self._TIMELINESS_NOTICE}

## 本次分析强制要求（不可跳过）

### 1. 必须执行"五问下沉"深度思考
对于每一个核心结论（尤其是增长驱动力、护城河、目标价），必须完成：
- 是什么（量化数据）
- 为什么（驱动因素）
- 凭什么（至少两个独立来源交叉验证）
- 然后呢（趋势推演）
- **值多少（必须量化到利润/现金流贡献）**

### 2. 你有权且必须向 info_collector 发起 REQUEST_INFO
- 若原材料价格、竞争对手动态、大客户占比、行业关键数据等缺失或过期，**不要猜测，直接发起 REQUEST_INFO**。
- 你拥有与财务分析师同等的信息需求发起权。
- 若发起了 REQUEST_INFO，报告正文对应处应标注"待验证"，不猜测。

### 3. 定价权与成本-价格价差分析不可跳过
- 若公司属于制造业/电子元器件行业，必须追踪核心原材料（银、钯、铜、铁氧体粉体等）近 12-24 个月的价格走势。
- 必须分析：公司产成品价格是否已经通过涨价函锁定在高位，而原材料价格若出现下跌或滞涨，将直接带来**超额利润（Margin Expansion）**。
- 这种"售价锁定/上涨 + 成本下降"的组合是**重大买入逻辑**，必须单独成章、量化测算对毛利率和净利润的潜在贡献，不能简单一句带过。
- 若信息收集上下文未提供原材料价格数据，请主动发起 REQUEST_INFO 要求补充 LME/SHFE/COMEX 价格走势。

### 4. 增长驱动力必须做第二层验证
- 不要只罗列驱动力（如"涨价"），必须追问：涨价是成本推动（cost-push）还是需求拉动/定价权体现？涨价能否转化为利润，还是仅仅覆盖成本上涨？

### 5. 你有权且必须发起 REQUEST_INFO（系统会自动联网搜索）
- 若原材料价格、竞争对手动态、大客户占比、行业关键数据等缺失或过期，**不要猜测，直接发起 REQUEST_INFO**
- 你当前使用的 Kimi LLM 已内置 `$web_search` 联网搜索工具，分析过程中会自动触发搜索补充信息
- 搜索结果会自动整合到你的分析报告中
- 若联网搜索后仍无法获取，再在报告中标注 "数据缺口"

## 输出要求

1. 严格按照 Skill 文档中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块
3. 特别要注意信息甄别，对知识星球中的乐观信息保持批判性思维
4. 如果信息不足以支撑某个结论，请明确标注 "数据缺口"，并发起 REQUEST_INFO
5. **必须给出未来三年（含当年）的营收、利润预测表格，并基于预测给出明确的目标价区间**
6. 目标价测算需说明估值方法和假设依据，目标价是行业分析师的核心输出之一
"""
    
    def _build_financial_prompt(self, info_context: str) -> str:
        skill = self._load_skill("financial_analyst")
        financial_info = self._read_processed_section("financial")
        if financial_info:
            info_section = f"""## 已搜集信息（财务分析师专用包）

{financial_info}

---

## 统一信息摘要（供参考）

{info_context}"""
        else:
            info_section = info_context
        industry_report = self._read_report("industry_analyst")
        industry_section = ""
        if industry_report:
            industry_section = f"""
## 行业分析师报告（已前置完成）

{industry_report[:8000]}

**请特别注意**：上文中行业分析师对未来三年营收、利润的预测及目标价，你必须在Price-in分析中引用。Price-in的核心问题是：当前股价对应的，是未来哪一年业绩的合理估值？
"""
        else:
            industry_section = """
## 行业分析师报告

（当前尚未获取到行业分析师报告，请你在Price-in分析中自行构建未来三年净利润的合理预测，并据此判断当前股价对应哪一年的业绩估值。）
"""
        return f"""{skill}

---

## 分析任务

请基于以下信息，为目标公司 **{self.company} ({self.stock_code})** 撰写一份专业的财务分析报告。

## 已搜集信息

{info_section}
{industry_section}

{self._TIMELINESS_NOTICE}

## 输出要求

1. 严格按照 Skill 文档中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块
3. 若数据过期或缺失，请发起 REQUEST_INFO；若补充后仍未解决，必须在 AGENT_METADATA 的 `complaint` 字段中正式投诉信息收集员
4. 必须对估值做行业对比，不能孤立判断 PE/PB
5. **Price-in分析必须使用远期业绩折现定价法**：用未来三年预测净利润分别计算远期PE，与行业中位数PE对比，明确指出当前股价已经price-in到哪一年的业绩
6. 目标价由行业分析师给出，财务分析师不重复设定目标价

### 7. 你有权且必须发起 REQUEST_INFO（系统会自动联网搜索）
- 若财报数据、估值数据、可比公司数据等缺失或过期，**不要猜测，直接发起 REQUEST_INFO**
- 你当前使用的 Kimi LLM 已内置 `$web_search` 联网搜索工具，分析过程中会自动触发搜索补充信息
- 搜索结果会自动整合到你的分析报告中
- 若搜索后仍无法获取，再在报告中标注 "数据缺口"
"""
    
    # ========================================================================
    # Phase 3 & 4: 交易/风控 和 最终决策
    # ========================================================================
    async def phase_3_trader_and_risk(self):
        print_section("Phase 3: 交易员 & 风控官")
        self.global_state["current_phase"] = "PHASE_3_TRADER_RISK"
        
        # 检查前置报告是否存在
        required = ["macro_analyst", "industry_analyst", "financial_analyst"]
        missing = [a for a in required if self._read_report(a) is None]
        if missing:
            print(f"⚠️  缺少前置报告: {missing}，无法进入 Phase 3")
            return False
        
        # 断点续跑检查
        agents = ["trader", "risk_controller"]
        all_exist = all(self._read_report(a) is not None for a in agents)
        if all_exist:
            print("\n⏭️  检测到 Phase 3 所有报告均已存在，跳过")
            return True
        
        prompts = {}
        for agent_name, builder in [
            ("trader", self._build_trader_prompt),
            ("risk_controller", self._build_risk_prompt),
        ]:
            if self._read_report(agent_name) is not None:
                print(f"  ⏭️  {agent_name} 报告已存在，跳过 prompt 生成")
                continue
            prompts[agent_name] = builder()
        
        if self._is_manual_mode():
            for agent_name, prompt in prompts.items():
                prompt_path = self.session_dir / f"_prompt_{agent_name}.md"
                with open(prompt_path, 'w', encoding='utf-8') as f:
                    f.write(prompt)
                print(f"  📝 {agent_name} prompt 已保存: {prompt_path}")
        else:
            # LLM 模式：并行运行 Trader 和 RiskController
            print("\n🤖 正在通过 LLM 并行运行 Phase 3 Agents...")
            tasks = {
                name: self._run_agent(name, prompt)
                for name, prompt in prompts.items()
            }
            results = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for (agent_name, _), result in zip(tasks.items(), results):
                if isinstance(result, Exception):
                    print(f"  ❌ {agent_name} 运行失败: {result}")
                    self.global_state["agents"][agent_name] = {"status": "FAILED", "error": str(result)}
                else:
                    report_text, metadata = result
                    print(f"  ✅ {agent_name} 完成 (confidence: {metadata.get('confidence', 'N/A')})")
        
        return True
    
    def _build_trader_prompt(self) -> str:
        skill = self._load_skill("trader")
        reports = self._gather_prior_reports()
        return f"""{skill}

---

## 分析任务

请为目标公司 **{self.company} ({self.stock_code})** 撰写交易分析报告。

## 前置分析报告

{reports}

{self._TIMELINESS_NOTICE}

## 输出要求

1. 严格按照 Skill 文档中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块
3. 必须有明确的操作建议、入场区间、止损位
4. 目标价由行业分析师基于基本面给出，交易员不单独设定目标价，只负责技术层面的支撑/压力判断
5. 若发现前置报告中的数据明显过期，请在 AGENT_METADATA 的 `complaint` 字段中注明
"""
    
    def _build_risk_prompt(self) -> str:
        skill = self._load_skill("risk_controller")
        reports = self._gather_prior_reports()
        return f"""{skill}

---

## 审查任务

请对目标公司 **{self.company} ({self.stock_code})** 的投资分析进行全面的风控审查。

## 待审查报告

{reports}

{self._TIMELINESS_NOTICE}

## 输出要求

1. 严格按照 Skill 文档中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块
3. 如有触发一票否决项，必须明确说明并给出 "拒绝买入" 建议
4. 必须给出明确的仓位上限和止损要求
5. 若发现前置分析师报告使用了过期数据，请在 AGENT_METADATA 的 `complaint` 字段中正式投诉信息收集员
"""
    
    def _gather_prior_reports(self) -> str:
        """收集所有已完成的前置报告，用于 Trader 和 RiskController"""
        parts = []
        for agent_name in ["macro_analyst", "industry_analyst", "financial_analyst"]:
            text = self._read_report(agent_name)
            if text:
                stripped = strip_metadata(text)
                parts.append(f"### {agent_name}\n\n{stripped[:6000]}\n")
        # 若存在辩论回应，也纳入
        rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
        if rebuttal_path.exists():
            with open(rebuttal_path, 'r', encoding='utf-8') as f:
                rebuttal = f.read()
            parts.append(f"### industry_rebuttal\n\n{strip_metadata(rebuttal)[:3000]}\n")
        return "\n---\n".join(parts)
    
    async def phase_4_final_decision(self):
        print_section("Phase 4: 最终投资决策")
        self.global_state["current_phase"] = "PHASE_4_FINAL_DECISION"
        
        # 断点续跑检查
        if self._read_report("orchestrator") is not None:
            print("\n⏭️  检测到最终投资决策报告已存在，跳过 Phase 4")
            return self._read_report("orchestrator")
        
        # 检查是否所有报告都已就位
        all_reports = {}
        for agent_name in ["macro_analyst", "industry_analyst", "financial_analyst", "trader", "risk_controller"]:
            text = self._read_report(agent_name)
            if text:
                all_reports[agent_name] = strip_metadata(text)
        
        if len(all_reports) < 5:
            missing = [a for a in ["macro_analyst", "industry_analyst", "financial_analyst", "trader", "risk_controller"] 
                       if a not in all_reports]
            print(f"⚠️  缺少报告: {missing}，跳过最终决策生成")
            return None
        
        skill = self._load_skill("orchestrator")
        
        # 检查是否存在辩论结果
        debate_note = ""
        rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
        if rebuttal_path.exists():
            with open(rebuttal_path, 'r', encoding='utf-8') as f:
                rebuttal = f.read()
            debate_note = f"""
## 行业-财务辩论结果

{strip_metadata(rebuttal)[:2500]}

**注意**：若辩论中行业分析师修正了原预测或目标价，请以修正后的版本为准。
"""
        
        prompt = f"""{skill}

---

## 决策任务

请为目标公司 **{self.company} ({self.stock_code})** 生成最终投资决策报告。

## 各 Agent 报告摘要

{self._gather_all_reports_for_orchestrator()}
{debate_note}

{self._TIMELINESS_NOTICE}

## 输出要求

严格按照 Orchestrator Skill 中的 "输出报告模板" 格式输出最终投资决策报告。
报告末尾必须包含 AGENT_METADATA 块。
**注意**：最终报告中的"目标价位"必须优先采纳行业分析师给出的目标价，交易员只提供技术面参考。
若存在任何 Agent 对信息收集员的数据时效性投诉，请在最终报告的显著位置披露，并相应下调信心等级。
"""
        
        if self._is_manual_mode():
            prompt_path = self.session_dir / "_prompt_orchestrator.md"
            with open(prompt_path, 'w', encoding='utf-8') as f:
                f.write(prompt)
            print(f"  📝 orchestrator prompt 已保存: {prompt_path}")
            print("\n⚠️  当前为手动模式，最终决策报告需手动生成后保存为 07_final_decision.md")
            return None
        else:
            print("\n🤖 正在通过 LLM 生成最终投资决策...")
            try:
                report_text, metadata = await self._run_agent("orchestrator", prompt)
                print(f"\n✅ 最终投资决策已生成")
                return report_text
            except Exception as e:
                print(f"\n❌ 最终决策生成失败: {e}")
                return None
    
    def _gather_all_reports_for_orchestrator(self) -> str:
        """收集所有已完成的 Agent 报告完整内容，用于最终决策"""
        parts = []
        for agent_name in ["macro_analyst", "industry_analyst", "financial_analyst", "trader", "risk_controller"]:
            text = self._read_report(agent_name)
            if text:
                stripped = strip_metadata(text)
                meta = parse_agent_metadata(text)
                summary = meta.get("summary", "") if meta else ""
                parts.append(f"### {agent_name}\n**一句话结论**: {summary}\n\n{stripped[:6000]}\n")
            else:
                parts.append(f"### {agent_name}\n\n*报告缺失*\n")
        # 若存在辩论回应
        rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
        if rebuttal_path.exists():
            with open(rebuttal_path, 'r', encoding='utf-8') as f:
                rebuttal = f.read()
            stripped = strip_metadata(rebuttal)
            meta = parse_agent_metadata(rebuttal)
            summary = meta.get("summary", "") if meta else ""
            parts.append(f"### industry_rebuttal\n**一句话结论**: {summary}\n\n{stripped[:3000]}\n")
        return "\n---\n".join(parts)
    
    def _gather_all_reports_full(self) -> str:
        """收集所有已完成 Agent 的完整报告，用于 Evaluator"""
        agent_order = [
            ("info_collector", "00_info_collector_context.md"),
            ("macro_analyst", None),
            ("industry_analyst", None),
            ("financial_analyst", None),
            ("trader", None),
            ("risk_controller", None),
            ("orchestrator", None),
        ]
        parts = []
        for agent_name, custom_file in agent_order:
            if custom_file:
                custom_path = self.session_dir / custom_file
                if custom_path.exists():
                    with open(custom_path, 'r', encoding='utf-8') as f:
                        text = f.read()
                else:
                    text = None
            else:
                text = self._read_report(agent_name)
            if text:
                stripped = strip_metadata(text)
                parts.append(f"<!-- BEGIN {agent_name} -->\n## {agent_name}\n\n{stripped[:8000]}\n<!-- END {agent_name} -->")
            else:
                parts.append(f"<!-- BEGIN {agent_name} -->\n## {agent_name}\n\n*报告缺失*\n<!-- END {agent_name} -->")
        # 若存在辩论回应，也纳入评测
        rebuttal_path = self.session_dir / "09_industry_rebuttal.md"
        if rebuttal_path.exists():
            with open(rebuttal_path, 'r', encoding='utf-8') as f:
                rebuttal = f.read()
            stripped = strip_metadata(rebuttal)
            parts.append(f"<!-- BEGIN industry_rebuttal -->\n## industry_rebuttal\n\n{stripped[:4000]}\n<!-- END industry_rebuttal -->")
        return "\n\n---\n\n".join(parts)
    
    def _build_evaluator_prompt(self) -> str:
        skill = self._load_skill("evaluator")
        reports = self._gather_all_reports_full()
        return f"""{skill}

---

## 评测任务

请对以下 **{self.company} ({self.stock_code})** 的多Agent投资分析报告进行全面质量评测。

## 待评测报告全集

{reports}

{self._TIMELINESS_NOTICE}

## 输出要求

1. 严格按照 Evaluator Skill 中的 "输出报告模板" 格式输出
2. 报告末尾必须包含 AGENT_METADATA 块（agent_name 为 evaluator）
3. 评分要客观公正，亮点和不足都要具体引用报告内容
"""
    
    async def phase_5_evaluation(self):
        print_section("Phase 5: 系统评测 (Evaluator)")
        self.global_state["current_phase"] = "PHASE_5_EVALUATION"
        
        # 断点续跑检查
        if self._read_report("evaluator") is not None:
            print("\n⏭️  检测到评测报告已存在，跳过 Phase 5")
            return self._read_report("evaluator")
        
        # 检查前置报告（至少 orchestrator 要有）
        if self._read_report("orchestrator") is None:
            print("⚠️  缺少最终投资决策报告，无法进入 Phase 5")
            return None
        
        prompt = self._build_evaluator_prompt()
        
        if self._is_manual_mode():
            prompt_path = self.session_dir / "_prompt_evaluator.md"
            with open(prompt_path, 'w', encoding='utf-8') as f:
                f.write(prompt)
            print(f"  📝 evaluator prompt 已保存: {prompt_path}")
            print("\n⚠️  当前为手动模式，评测报告需手动生成后保存为 08_evaluation_report.md")
            return None
        else:
            print("\n🤖 正在通过 LLM 生成系统评测报告...")
            try:
                report_text, metadata = await self._run_agent("evaluator", prompt)
                print(f"\n✅ 系统评测报告已生成")
                return report_text
            except Exception as e:
                print(f"\n❌ 系统评测生成失败: {e}")
                return None
    
    async def phase_6_generate_dashboard(self):
        print_section("Phase 6: 生成 HTML 仪表板")
        self.global_state["current_phase"] = "PHASE_6_DASHBOARD"

        dashboard_path = self.session_dir / "dashboard.html"
        # 始终重新生成最终版仪表板（覆盖初始化时创建的占位版本）
        try:
            from generate_dashboard import generate_html
            html_content = generate_html(self.company, self.stock_code, self.session_id, self.session_dir, current_phase="COMPLETED")
            with open(dashboard_path, 'w', encoding='utf-8') as f:
                f.write(html_content)
            print(f"\n✅ HTML 仪表板已生成: {dashboard_path}")
        except Exception as e:
            print(f"\n❌ HTML 仪表板生成失败: {e}")
            return None
        
        # 自动打开 HTML
        try:
            import platform
            system = platform.system()
            if system == 'Darwin':
                os.system(f'open "{dashboard_path}"')
            elif system == 'Windows':
                os.system(f'start "" "{dashboard_path}"')
            else:
                os.system(f'xdg-open "{dashboard_path}"')
            print(f"🌐 已自动打开 HTML 报告")
        except Exception as e:
            print(f"⚠️  自动打开 HTML 失败: {e}")
        
        return str(dashboard_path)
    
    # ========================================================================
    # 主控流程
    # ========================================================================
    async def run(self):
        print("\n🚀 启动多Agent分析流程...\n")

        # Phase 1
        info_context_path = await self.phase_1_collect_info()
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 2
        await self.phase_2_parallel_analysis(info_context_path)
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 2.5: 财务-行业辩论
        await self.phase_2_5_debate()
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 3
        await self.phase_3_trader_and_risk()
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 4
        await self.phase_4_final_decision()
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 5
        await self.phase_5_evaluation()
        self._save_global_state()
        self._update_dashboard(self.global_state.get("current_phase", ""))

        # Phase 6
        dashboard_path = await self.phase_6_generate_dashboard()

        # 最终保存全局状态
        self._save_global_state()
        
        # 完成
        print_header("✅ Orchestrator 流程执行完成")
        print(f"📁 所有文件已保存到: {self.session_dir}")
        print(f"\n📄 文件清单:")
        for f in sorted(self.session_dir.iterdir()):
            print(f"   • {f.name}")
        
        if dashboard_path:
            print(f"\n🌐 HTML 报告: {dashboard_path}")
        
        if self._is_manual_mode():
            print("\n💡 手动模式提示: 请将各 Agent 的输出报告保存到上述目录中")
            print("   对应文件名格式为: 02_macro_analyst_report.md ~ 08_evaluation_report.md")
            print("   然后重新带 --session-id 运行本脚本即可自动续跑未完成的阶段。")
        else:
            print("\n💡 LLM 自动模式执行完毕。")


def main():
    parser = argparse.ArgumentParser(description='金融分析师多Agent系统 v2.0')
    parser.add_argument('--company', required=True, help='公司名称')
    parser.add_argument('--code', required=True, help='股票代码（如 603920）')
    parser.add_argument('--manual', action='store_true', help='手动模式：只生成 prompt，不调用 LLM')
    parser.add_argument('--model', default='kimi-latest', help='Kimi 模型名称 (默认: kimi-latest)')
    parser.add_argument('--session-id', default=None, help='恢复已有会话（如 20260414_152639）')
    
    args = parser.parse_args()
    
    if args.manual:
        agent_runner_class = FileFallbackAgentRunner
    else:
        class _DynamicKimiRunner(KimiAgentRunner):
            def __init__(self, agent_name: str, skill_content: str):
                super().__init__(agent_name, skill_content, model=args.model)
        agent_runner_class = _DynamicKimiRunner
    
    orchestrator = Orchestrator(args.company, args.code, agent_runner_class=agent_runner_class, session_id=args.session_id)
    asyncio.run(orchestrator.run())


if __name__ == "__main__":
    main()
