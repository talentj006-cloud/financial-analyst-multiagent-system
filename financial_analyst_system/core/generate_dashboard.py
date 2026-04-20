#!/usr/bin/env python3
"""
生成多Agent分析HTML仪表板（支持实时监控）
"""
import json
import re
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).parent.parent
REPORTS_DIR = BASE_DIR / "reports"


def _read_file(path: Path) -> str:
    if path.exists():
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()
    return ""


def _extract_metadata(md_content: str) -> dict:
    m = re.search(r'<!-- AGENT_METADATA\s*({.+?})\s*-->', md_content, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    return {}


def _extract_metadata_summary(md_content: str) -> str:
    return _extract_metadata(md_content).get('summary', '')


def _extract_kv(text: str, key: str) -> str:
    for line in text.split('\n'):
        prefix1 = f'- **{key}":'
        prefix2 = f'- **{key}**:**'
        prefix3 = f'- **{key}**:'
        stripped = line.strip()
        if stripped.startswith(prefix1) or stripped.startswith(prefix2) or stripped.startswith(prefix3):
            parts = line.split(':', 1)
            if len(parts) == 2:
                return parts[1].strip().strip('`').strip('*')
    return ""


def _safe_html(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _extract_section_paragraph(content: str, section_titles: list) -> str:
    """尝试从指定章节标题后提取第一段有意义的正文"""
    lines = content.split('\n')
    for i, line in enumerate(lines):
        stripped = line.strip()
        for title in section_titles:
            if stripped.startswith(title) or stripped.lower().startswith(title.lower()):
                for j in range(i + 1, min(i + 20, len(lines))):
                    candidate = lines[j].strip()
                    # 跳过空行、Markdown标题、表格分隔线、短分隔符
                    if not candidate or candidate.startswith('#') or candidate.startswith('|'):
                        continue
                    # 允许列表项，但排除纯分隔线 "---" 或 "***"
                    if candidate in ('---', '***', '___', '-', '*'):
                        continue
                    # 排除过短的列表标记（如单独一个 "- " 或 "* "）
                    if (candidate.startswith('- ') or candidate.startswith('* ')) and len(candidate) < 5:
                        continue
                    return candidate
    return ""


def _fetch_public_news(stock_code: str, company_name: str = "", business_desc: str = "", limit: int = 15) -> list:
    """通过 akshare 获取东方财富个股最新新闻，并使用智能筛选器"""
    try:
        import akshare as ak
        from tools.intelligent_news_filter import IntelligentNewsFilter

        news = []

        # 方法: 使用 stock_news_em（返回中文列名）
        try:
            df = ak.stock_news_em(symbol=stock_code)
            if df is not None and not df.empty:
                print(f"✅ 成功获取 {len(df)} 条原始新闻数据")
                for _, row in df.head(limit * 2).iterrows():  # 获取更多用于筛选
                    title = str(row.get("新闻标题", row.get("title", ""))).strip()
                    url = str(row.get("新闻链接", row.get("url", ""))).strip()
                    content = str(row.get("新闻内容", row.get("content", ""))).strip()
                    publish_time = str(row.get("发布时间", row.get("pub_time", row.get("publish_time", "未知"))))
                    source = str(row.get("文章来源", row.get("source", "东方财富"))).strip()

                    # 如果 content 为空，使用 title 作为内容
                    if not content or content == "nan":
                        content = title

                    news.append({
                        "title": title,
                        "url": url,
                        "content": content,
                        "publish_time": publish_time,
                        "source": source,
                    })
        except Exception as e:
            print(f"⚠️ 获取新闻失败: {e}")
            import traceback
            traceback.print_exc()

        print(f"📰 原始新闻数量: {len(news)}")

        # 使用智能筛选器
        if news and (company_name or business_desc):
            print("🔍 使用智能筛选器筛选新闻...")
            try:
                filter = IntelligentNewsFilter(company_name, stock_code, business_desc)
                filtered_news = filter.filter_and_rank_news(news, top_n=limit)

                # 输出关键词信息
                keyword_report = filter.generate_keyword_report()
                print(f"🔑 提取关键词数: {keyword_report['total_keywords_count']}")
                for category, keywords in keyword_report['keyword_categories'].items():
                    if keywords:
                        print(f"   {category}: {', '.join(keywords[:5])}")  # 只显示前5个

                print(f"📰 筛选后新闻数量: {len(filtered_news)}")

                # 添加筛选后的得分信息
                for i, news_item in enumerate(filtered_news, 1):
                    news_item["rank"] = i
                    news_item["total_score"] = round(news_item.get("total_score", 0), 2)
                    news_item["relevance_score"] = round(news_item.get("relevance_score", 0), 1)
                    news_item["time_score"] = round(news_item.get("time_score", 0), 1)
                    news_item["matched_keywords"] = news_item.get("matched_keywords", [])

                return filtered_news
            except Exception as e:
                print(f"⚠️ 智能筛选失败，使用原始新闻: {e}")
                import traceback
                traceback.print_exc()

        print(f"📰 最终返回 {len(news[:limit])} 条新闻")
        return news[:limit]

    except Exception as e:
        print(f"⚠️ 获取公开新闻失败: {e}")
        import traceback
        traceback.print_exc()
        return []


def _read_agent_summary(session_dir: Path, agent_name: str, current_phase: str = "") -> dict:
    file_map = {
        "macro_analyst": "02_macro_analyst_report.md",
        "industry_analyst": "03_industry_analyst_report.md",
        "financial_analyst": "04_financial_analyst_report.md",
        "trader": "05_trader_report.md",
        "risk_controller": "06_risk_controller_report.md",
    }
    path = session_dir / file_map.get(agent_name, "")
    content = _read_file(path)
    summary = _extract_metadata_summary(content)
    exists = bool(content)

    phase_agent_map = {
        "macro_analyst": "PHASE_2",
        "industry_analyst": "PHASE_2",
        "financial_analyst": "PHASE_2",
        "trader": "PHASE_3",
        "risk_controller": "PHASE_3",
    }
    is_running = not exists and phase_agent_map.get(agent_name, "") in current_phase

    if summary:
        display = _safe_html(summary)
    elif exists:
        display = ""
        # 策略1：搜索一句话结论 / Summary / 核心结论
        m = re.search(r'[一句话|核心][结结]论[:：]\s*(.+)', content)
        if not display and m:
            display = m.group(1).strip()
        # 策略2：按Agent类型提取特定章节
        if not display:
            if agent_name == "industry_analyst":
                display = _extract_section_paragraph(content, ["## 6. 综合评级与投资建议", "### 6.3 未来三年财务预测与目标价", "### 6.4 投资建议", "## 6.综合评级与投资建议"])
            elif agent_name == "financial_analyst":
                # 优先提取具体结论/评级/建议，比大章节标题更精准
                display = _extract_section_paragraph(content, ["### 5.3 Price-in 结论", "### 6.3 Price-in 评级", "### 6.4 投资建议", "### Price-in 结论", "### 投资建议调整", "### 投资建议"])
                if not display:
                    display = _extract_section_paragraph(content, ["## 6. 综合结论与投资建议", "## 6.综合结论与投资建议", "## 5. 股价预期反映度分析（Price-in）", "## 5.股价预期反映度分析（Price-in）"])
                if not display:
                    display = _extract_section_paragraph(content, ["## 7. 综合输出"])
            elif agent_name == "macro_analyst":
                display = _extract_section_paragraph(content, ["## 8. 宏观对目标公司的影响", "### 8.1 直接影响", "## 7. 宏观对目标公司的影响"])
            elif agent_name == "trader":
                display = _extract_section_paragraph(content, ["### 8.1 操作建议", "## 8. 交易建议", "### 7.3 时间周期策略"])
            elif agent_name == "risk_controller":
                display = _extract_section_paragraph(content, ["### 5.1 风控审查结论", "## 5. 风控审查结论", "### 4.1 系统性风险"])
        # 策略3：回退到第一段非标题正文
        if not display:
            lines = [l.strip() for l in content.split('\n') if l.strip() and not l.strip().startswith('#') and not l.strip().startswith('<!--')]
            display = lines[0][:300] if lines else "报告已生成，暂无摘要"
        display = _safe_html(display)
    elif is_running:
        display = "🔄 分析进行中..."
    else:
        display = "⏳ 等待分析..."

    full = _safe_html(content) if exists else ""
    return {"exists": exists, "display": display, "is_running": is_running, "full": full}


def _build_company_intro(data_md_path: Path, final_md_path: Path) -> dict:
    data_content = _read_file(data_md_path)
    final_content = _read_file(final_md_path)

    company_name = _extract_kv(data_content, "公司名称") or _extract_kv(data_content, "公司全称")
    industry = _extract_kv(data_content, "所属行业")
    listed_date = _extract_kv(data_content, "上市日期")
    reg_cap = _extract_kv(data_content, "注册资金")
    legal_rep = _extract_kv(data_content, "法人代表")
    market = _extract_kv(data_content, "所属市场")

    business = ""
    if "电感" in data_content or "电感" in final_content:
        business = "主要从事片式电感器、片式压敏电阻器、LTCC滤波器、钽电容等被动电子元器件的研发、生产与销售。产品广泛应用于消费电子、通信设备、汽车电子及AI服务器等领域。"
    elif "PCB" in data_content or "电路板" in data_content:
        business = "主要从事印制电路板（PCB）的研发、生产与销售，产品覆盖高端服务器、汽车电子、通信设备等领域。"
    else:
        business = "主要从事电子元器件及相关产品的研发、生产与销售。"

    reliability_score = 75
    reliability_reasons = []

    if listed_date and listed_date[:4].isdigit():
        years = datetime.now().year - int(listed_date[:4])
        if years >= 15:
            reliability_score += 10
            reliability_reasons.append(f"上市超{years}年，经营历史较长")
        elif years >= 5:
            reliability_score += 5
            reliability_reasons.append(f"上市{years}年，具备一定经营积累")

    if market and "主板" in market:
        reliability_score += 5
        reliability_reasons.append("深交所主板上市，监管要求较严")

    if "财务质量稳健" in final_content or "财务基本面稳健" in final_content:
        reliability_score += 5
        reliability_reasons.append("财务分析师判定财务质量稳健")
    if "一票否决" in final_content and "否" in final_content:
        reliability_score += 5
        reliability_reasons.append("风控官未触发一票否决项")

    if reliability_score >= 85:
        reliability_level = "高"
        reliability_color = "#34a853"
    elif reliability_score >= 70:
        reliability_level = "较高"
        reliability_color = "#1a73e8"
    else:
        reliability_level = "一般"
        reliability_color = "#fbbc04"

    return {
        "company_name": company_name or "未知",
        "industry": industry or "电子元器件",
        "business": business,
        "listed_date": listed_date or "未知",
        "reg_cap": reg_cap or "未知",
        "legal_rep": legal_rep or "未知",
        "market": market or "未知",
        "reliability_score": min(reliability_score, 98),
        "reliability_level": reliability_level,
        "reliability_color": reliability_color,
        "reliability_reasons": reliability_reasons,
    }


def _extract_final_decision(final_content: str) -> dict:
    result = {
        "recommendation": "观望",
        "confidence": "中等",
        "risk_level": "中等",
        "position": "不超过10%",
        "entry": "待定",
        "target": "待定",
        "stop_loss": "待定",
    }
    m = re.search(r'\*\*建议操作\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["recommendation"] = m.group(1).strip()
    m = re.search(r'\*\*信心等级\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["confidence"] = m.group(1).strip()
    m = re.search(r'\*\*风险等级\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["risk_level"] = m.group(1).strip()
    m = re.search(r'(?:建议仓位|仓位上限)[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["position"] = m.group(1).strip()
    m = re.search(r'\*\*建议入场区间\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if not m:
        m = re.search(r'(?:入场区间|建议入场)[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["entry"] = m.group(1).strip()
    m = re.search(r'\*\*目标价位\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if not m:
        m = re.search(r'(?:目标价位)[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["target"] = m.group(1).strip()
    m = re.search(r'\*\*止损价位\*\*[:|\|]\s*([^\n\|]+)', final_content)
    if not m:
        m = re.search(r'(?:止损价位|硬止损位)[:|\|]\s*([^\n\|]+)', final_content)
    if m:
        result["stop_loss"] = m.group(1).strip()
    return result


def _get_phase_status(session_dir: Path, current_phase: str) -> list:
    phases = [
        ("phase_1", "1. 信息搜集", (session_dir / "00_info_collector_context.md").exists()),
        ("phase_2", "2. 并行分析", all((session_dir / f"{i:02d}_{name}_report.md").exists() for i, name in [(2, "macro_analyst"), (3, "industry_analyst"), (4, "financial_analyst")])),
        ("phase_3", "3. 交易风控", all((session_dir / f"{i:02d}_{name}_report.md").exists() for i, name in [(5, "trader"), (6, "risk_controller")])),
        ("phase_4", "4. 最终决策", (session_dir / "07_final_decision.md").exists()),
        ("phase_5", "5. 系统评测", (session_dir / "08_evaluation_report.md").exists()),
        ("phase_6", "6. 生成报告", (session_dir / "dashboard.html").exists()),
    ]
    result = []
    phase_map = {"PHASE_1": "phase_1", "PHASE_2": "phase_2", "PHASE_3": "phase_3", "PHASE_4": "phase_4", "PHASE_5": "phase_5", "PHASE_6": "phase_6"}
    mapped_current = None
    for k, v in phase_map.items():
        if k in current_phase:
            mapped_current = v
            break

    running_found = False
    for pid, name, done in phases:
        if done:
            status = "done"
        elif pid == mapped_current and not running_found:
            status = "running"
            running_found = True
        else:
            status = "pending"
        result.append({"id": pid, "name": name, "status": status})
    return result


def generate_html(company_name, stock_code, session_id, session_dir=None, current_phase=""):
    if session_dir is None:
        session_dir = REPORTS_DIR / f"{session_id}_{company_name}"
    else:
        session_dir = Path(session_dir)

    zsxq_file = REPORTS_DIR / f"zsxq_{company_name}.json"
    zsxq_data = {}
    if zsxq_file.exists():
        with open(zsxq_file, 'r', encoding='utf-8') as f:
            zsxq_data = json.load(f)

    data_md_candidates = list(REPORTS_DIR.glob(f"data_{stock_code}_*.md"))
    data_md_path = data_md_candidates[0] if data_md_candidates else Path("")

    final_file = session_dir / "07_final_decision.md"
    final_content = _read_file(final_file)

    decision = _extract_final_decision(final_content)
    intro = _build_company_intro(data_md_path, final_file)
    phases = _get_phase_status(session_dir, current_phase)
    is_complete = all(p["status"] == "done" for p in phases)

    recent_topics = []
    topics_source = zsxq_data.get('topics', zsxq_data.get('results', {}).get('topics', []))
    if topics_source:
        for t in topics_source[:5]:
            recent_topics.append({
                'title': _safe_html(t.get('title', t.get('topic_title', '无标题'))),
                'date': t.get('create_time', t.get('time', '未知')),
                'group': _safe_html(t.get('group', t.get('group_name', '知识星球'))),
                'content': _safe_html(t.get('content', t.get('excerpt', ''))[:150] + '...'),
            })

    macro = _read_agent_summary(session_dir, "macro_analyst", current_phase)
    industry = _read_agent_summary(session_dir, "industry_analyst", current_phase)
    financial = _read_agent_summary(session_dir, "financial_analyst", current_phase)
    trader = _read_agent_summary(session_dir, "trader", current_phase)
    risk = _read_agent_summary(session_dir, "risk_controller", current_phase)

    # 收集各 Agent 对数据时效性的投诉
    complaints = []
    agent_file_map = {
        "宏观分析师": "02_macro_analyst_report.md",
        "行业分析师": "03_industry_analyst_report.md",
        "财务分析师": "04_financial_analyst_report.md",
        "交易员": "05_trader_report.md",
        "风控官": "06_risk_controller_report.md",
        " orchestrator": "07_final_decision.md",
    }
    for agent_label, filename in agent_file_map.items():
        path = session_dir / filename
        if path.exists():
            meta = _extract_metadata(_read_file(path))
            complaint = meta.get("complaint", "").strip()
            if complaint:
                complaints.append((agent_label, complaint))

    complaints_html = ""
    if complaints:
        items = "\n".join([f'<li><strong>{a}</strong>: {_safe_html(c)}</li>' for a, c in complaints])
        complaints_html = f'''
        <div class="complaints-banner">
            <div class="section-title" style="margin:0 0 10px 0; border-bottom:none; color:#fff;">⚠️ 数据时效性投诉</div>
            <ul>{items}</ul>
            <p style="margin-top:10px; font-size:0.85rem; opacity:0.9;">以上 Agent 认为信息收集员提供的数据存在时效性问题，请审慎参考本报告结论。</p>
        </div>'''

    rec = decision["recommendation"]
    rec_color = "#fbbc04"
    if "买入" in rec or "建仓" in rec or "参与" in rec:
        rec_color = "#34a853"
    elif "卖出" in rec or "清仓" in rec:
        rec_color = "#ea4335"

    progress_html = ""
    for p in phases:
        icon = {"done": "✅", "running": "🔄", "pending": "⏳"}[p["status"]]
        progress_html += f'<div class="step {p["status"]}">{icon} {p["name"]}</div>'

    topics_html = ""
    if recent_topics:
        for idx, topic in enumerate(recent_topics):
            topic_id = f"zsxq-topic-{idx:03d}"
            # 如果内容太长，截断显示
            short_content = topic['content'][:200] + '...' if len(topic['content']) > 200 else topic['content']
            topics_html += f'''
            <div class="topic-item">
                <h4>{topic['title']}</h4>
                <div class="topic-meta">
                    <span class="badge badge-date">📅 {topic['date']}</span>
                    <span class="badge badge-group">📡 {topic['group']}</span>
                </div>
                <div class="content-wrapper">
                    <div class="expandable-content" id="{topic_id}" style="max-height: 250px; overflow-y: auto;">
                        <div class="topic-content">{topic['content']}</div>
                    </div>
                    <button class="toggle-btn" onclick="toggleContent('{topic_id}', this)">📖 展开全文</button>
                </div>
            </div>'''
    else:
        topics_html = '<p style="color: var(--text-secondary);">暂无知识星球讨论数据</p>'

    reliability_reasons_html = "\n".join([f"<li>{r}</li>" for r in intro["reliability_reasons"]])

    # 辩论区域
    debate_section_html = ""
    rebuttal_path = session_dir / "09_industry_rebuttal.md"
    financial_path = session_dir / "04_financial_analyst_report.md"
    final_path = session_dir / "07_final_decision.md"

    # 从最终决策中提取辩论信息
    final_debate_content = ""
    if final_path.exists():
        final_content = _read_file(final_path)
        # 提取"辩论结果披露"章节
        debate_match = re.search(r'## 4\. 辩论结果披露[\s\S]*?(?=##|$)', final_content)
        if debate_match:
            final_debate_content = _safe_html(debate_match.group(0))

    if rebuttal_path.exists():
        with open(rebuttal_path, 'r', encoding='utf-8') as f:
            rebuttal_text = f.read()
        # 保留完整的辩论内容，不截断
        rebuttal_full = _safe_html(rebuttal_text)
        debate_id = "debate-content-001"
        debate_section_html = f'''
        <div class="topics-section">
            <div class="section-title">⚡ 财务-行业分析师辩论</div>
            <div class="topic-item" style="border-left-color: #ff9800;">
                <h4>行业分析师对财务质疑的回应</h4>
                <div class="content-wrapper">
                    <div class="expandable-content" id="{debate_id}" style="max-height: 350px; overflow-y: auto;">
                        <div class="topic-content" style="font-size:0.9rem;">{rebuttal_full}</div>
                    </div>
                    <button class="toggle-btn" onclick="toggleContent('{debate_id}', this)">📖 展开全文</button>
                </div>
                {f'<div style="margin-top:15px; padding:12px; background:#fff3e0; border-radius:8px; border-left:3px solid #ff9800;"><strong>最终决策中的辩论总结：</strong><br>{final_debate_content}</div>' if final_debate_content else ''}
                <p style="margin-top:10px; font-size:0.8rem; color:var(--text-secondary);">原始文件: 09_industry_rebuttal.md</p>
            </div>
        </div>'''
    elif financial_path.exists():
        with open(financial_path, 'r', encoding='utf-8') as f:
            fin_text = f.read()
        if "对行业分析师预期的财务验证结果" in fin_text:
            # 检查是否建议辩论
            if "建议触发与行业分析师的辩论" in fin_text:
                debate_section_html = '''
        <div class="topics-section">
            <div class="section-title">⚡ 财务-行业分析师辩论状态</div>
            <div class="topic-item" style="border-left-color: #ea4335;">
                <h4>财务分析师已提出质疑，等待行业分析师回应</h4>
                <div class="topic-content">辩论 prompt 已保存为 _debate_prompt_industry.md，请将行业分析师回应保存为 09_industry_rebuttal.md 后刷新本页面。</div>
            </div>
        </div>'''
            else:
                debate_section_html = '''
        <div class="topics-section">
            <div class="section-title">⚡ 财务-行业分析师辩论状态</div>
            <div class="topic-item" style="border-left-color: var(--secondary);">
                <h4>未发现重大分歧</h4>
                <div class="topic-content">财务分析师已完成对行业预期的验证，未触发正式辩论。</div>
            </div>
        </div>'''

    # 公开新闻区域
    public_news = _fetch_public_news(stock_code, company_name, intro["business"])
    public_news_html = ""
    if public_news:
        news_items = ""
        for idx, item in enumerate(public_news):
            news_id = f"public-news-{idx:03d}"
            title = _safe_html(item["title"])
            url = item["url"] if item["url"] else "#"
            content = _safe_html(item["content"])
            # 如果没有 content，使用标题作为内容
            if not content or content == "None":
                content = title
            pt = _safe_html(item["publish_time"])
            src = _safe_html(item["source"])

            # 智能筛选信息
            total_score = item.get("total_score", 0)
            relevance_score = item.get("relevance_score", 0)
            time_score = item.get("time_score", 0)
            matched_keywords = item.get("matched_keywords", [])

            # 根据得分设置样式
            if total_score >= 20:
                priority_color = "#ea4335"  # 红色 - 高优先级
                priority_label = "🔥 高"
            elif total_score >= 10:
                priority_color = "#fbbc04"  # 黄色 - 中优先级
                priority_label = "⭐ 中"
            else:
                priority_color = "#34a853"  # 绿色 - 一般优先级
                priority_label = "📋 一般"

            # 如果内容太长，截断预览
            short_content = content[:180] + "..." if len(content) > 180 else content

            # 关键词标签
            keyword_tags = ""
            if matched_keywords:
                for kw in matched_keywords[:3]:  # 最多显示3个关键词
                    keyword_tags += f'<span class="badge badge-keyword">{_safe_html(kw)}</span>'

            news_items += f'''
            <div class="topic-item" style="border-left-color: {priority_color};">
                <div style="display:flex; justify-content:space-between; align-items:flex-start;">
                    <h4 style="flex:1; margin:0;"><a href="{url}" target="_blank" style="color:var(--primary); text-decoration:none;" title="点击查看原文">{title}</a></h4>
                    <span class="badge" style="background:{priority_color}; color:white; font-size:0.7rem;">{priority_label}</span>
                </div>
                <div class="topic-meta">
                    <span class="badge badge-date">📅 {pt}</span>
                    <span class="badge badge-group">📡 {src}</span>
                    <span class="badge badge-score">🎯 {total_score}分</span>
                </div>
                {f'<div style="margin:8px 0;">{keyword_tags}</div>' if keyword_tags else ''}
                <div class="content-wrapper">
                    <div class="expandable-content" id="{news_id}" style="max-height: 200px; overflow-y: auto;">
                        <div class="topic-content">{content}</div>
                    </div>
                    <button class="toggle-btn" onclick="toggleContent('{news_id}', this)">📖 展开全文</button>
                </div>
            </div>'''
        public_news_html = f'''
        <div class="topics-section">
            <div class="section-title">📰 公开市场最新资讯 ({len(public_news)} 条) - 智能筛选</div>
            <div style="background:#e3f2fd; padding:12px; border-radius:8px; margin-bottom:15px; border-left:4px solid var(--primary);">
                <strong>🔍 智能筛选说明：</strong>
                <ul style="margin:8px 0 0 20px; font-size:0.85rem; color:var(--text-secondary);">
                    <li><strong>关键词提取</strong>：根据公司业务自动提取23个相关关键词（公司、业务、行业、客户等）</li>
                    <li><strong>相关性评分</strong>：基于关键词匹配计算新闻相关性（0-50分）</li>
                    <li><strong>时间评分</strong>：根据新闻新鲜度计算时间得分（1-10分）</li>
                    <li><strong>综合得分</strong>：相关性 × 0.6 + 时间 × 0.4，过滤相关性低于2分的新闻</li>
                    <li><strong>优先级标注</strong>：🔥高(>20分)、⭐中(10-20分)、📋一般(5-10分)</li>
                </ul>
            </div>
            {news_items}
        </div>'''
    else:
        public_news_html = '''
        <div class="topics-section">
            <div class="section-title">📰 公开市场最新资讯</div>
            <p style="color: var(--text-secondary);">暂无最新公开资讯（可能网络连接异常或数据接口暂时不可用）</p>
        </div>'''

    def agent_card(name, icon, css_class, data):
        status_badge = ""
        if data["is_running"]:
            status_badge = '<span class="agent-badge running">进行中</span>'
        elif data["exists"]:
            status_badge = '<span class="agent-badge done">已完成</span>'
        else:
            status_badge = '<span class="agent-badge pending">待开始</span>'
        if data.get("full"):
            body = f'''<p style="font-weight:600; margin-bottom:8px; color:var(--text);">{data['display']}</p>
                    <hr style="border:0; border-top:1px solid var(--border); margin:10px 0;">
                    <pre class="report-body">{data['full']}</pre>'''
        else:
            body = f'<p>{data["display"]}</p>'
        return f'''
            <div class="agent-card">
                <div class="agent-header {css_class}">{icon} {name} {status_badge}</div>
                <div class="agent-content">
                    {body}
                </div>
            </div>'''

    html_content = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    {'<meta http-equiv="refresh" content="10">' if not is_complete else ''}
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>金融分析师多Agent系统 - {company_name}投资分析报告</title>
    <style>
        :root {{
            --primary: #1a73e8;
            --secondary: #34a853;
            --warning: #fbbc04;
            --danger: #ea4335;
            --info: #4285f4;
            --bg: #f8f9fa;
            --card: #ffffff;
            --text: #202124;
            --text-secondary: #5f6368;
            --border: #dadce0;
        }}
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
        }}
        .header {{
            background: linear-gradient(135deg, var(--primary) 0%, #0d47a1 100%);
            color: white;
            padding: 30px 20px;
            text-align: center;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        .header h1 {{ font-size: 2.2rem; margin-bottom: 8px; font-weight: 600; }}
        .header .subtitle {{ font-size: 1.1rem; opacity: 0.9; }}
        .header .meta {{ margin-top: 15px; font-size: 0.85rem; opacity: 0.8; }}
        .container {{ max-width: 1400px; margin: 0 auto; padding: 25px 20px; }}
        .progress-bar {{
            display: flex;
            justify-content: space-between;
            margin-bottom: 30px;
            flex-wrap: wrap;
            gap: 10px;
        }}
        .step {{
            flex: 1;
            min-width: 140px;
            text-align: center;
            padding: 12px 8px;
            border-radius: 8px;
            font-size: 0.85rem;
            font-weight: 600;
            transition: all 0.3s;
        }}
        .step.done {{ background: #e8f5e9; color: #2e7d32; border: 2px solid #34a853; }}
        .step.running {{ background: #e3f2fd; color: #1565c0; border: 2px solid #1a73e8; animation: pulse 2s infinite; }}
        .step.pending {{ background: #f5f5f5; color: #757575; border: 2px solid #e0e0e0; }}
        @keyframes pulse {{ 0% {{ opacity: 1; box-shadow: 0 0 0 0 rgba(26,115,232,0.4); }} 50% {{ opacity: 0.85; box-shadow: 0 0 0 8px rgba(26,115,232,0); }} 100% {{ opacity: 1; box-shadow: 0 0 0 0 rgba(26,115,232,0); }} }}
        .summary-cards {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 15px;
            margin-bottom: 30px;
        }}
        .summary-card {{
            background: var(--card);
            border-radius: 12px;
            padding: 20px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            text-align: center;
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        .summary-card:hover {{ transform: translateY(-3px); box-shadow: 0 6px 18px rgba(0,0,0,0.1); }}
        .summary-card .icon {{ font-size: 1.8rem; margin-bottom: 8px; }}
        .summary-card .label {{ font-size: 0.8rem; color: var(--text-secondary); margin-bottom: 4px; }}
        .summary-card .value {{ font-size: 1.3rem; font-weight: 700; }}
        .section-title {{
            font-size: 1.3rem;
            font-weight: 600;
            margin: 25px 0 18px;
            padding-bottom: 10px;
            border-bottom: 2px solid var(--border);
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .topics-section {{
            background: var(--card);
            border-radius: 12px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            padding: 22px;
            margin-bottom: 20px;
        }}
        .topic-item {{
            padding: 15px;
            border-left: 4px solid var(--primary);
            background: var(--bg);
            margin-bottom: 10px;
            border-radius: 0 8px 8px 0;
            max-height: 320px;
            overflow-y: auto;
        }}
        .topic-item h4 {{ color: var(--text); margin-bottom: 5px; font-size: 0.95rem; }}
        .topic-meta {{ font-size: 0.8rem; color: var(--text-secondary); margin-bottom: 6px; }}
        .topic-content {{ color: var(--text); line-height: 1.6; font-size: 0.9rem; max-height: 300px; overflow-y: auto; }}
        .report-body {{ white-space: pre-wrap; word-wrap: break-word; font-family: inherit; font-size: 0.85rem; line-height: 1.6; color: var(--text-secondary); margin: 0; }}
        .badge {{ display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 0.7rem; font-weight: 600; margin-right: 5px; }}
        .badge-date {{ background: #e3f2fd; color: var(--primary); }}
        .badge-group {{ background: #e8f5e9; color: var(--secondary); }}
        .badge-score {{ background: #fff3e0; color: #f57c00; }}
        .badge-keyword {{ background: #f3e5f5; color: #7b1fa2; }}
        .complaints-banner {{ background: linear-gradient(135deg, #ea4335 0%, #b71c1c 100%); color: white; border-radius: 12px; padding: 20px 22px; margin-bottom: 25px; box-shadow: 0 4px 12px rgba(234,67,53,0.3); }}
        .complaints-banner ul {{ margin: 0; padding-left: 18px; font-size: 0.95rem; line-height: 1.7; }}
        .complaints-banner li {{ margin-bottom: 6px; }}
        .agents-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 18px;
            margin-bottom: 25px;
        }}
        .agent-card {{
            background: var(--card);
            border-radius: 12px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            overflow: hidden;
        }}
        .agent-header {{
            padding: 14px 18px;
            color: white;
            font-weight: 600;
            font-size: 0.95rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
        }}
        .agent-header.company {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); }}
        .agent-header.macro {{ background: linear-gradient(135deg, #fa709a 0%, #fee140 100%); }}
        .agent-header.industry {{ background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); }}
        .agent-header.financial {{ background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%); }}
        .agent-header.trader {{ background: linear-gradient(135deg, #30cfd0 0%, #330867 100%); }}
        .agent-header.risk {{ background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); }}
        .agent-content {{ padding: 18px; max-height: 380px; overflow-y: auto; }}
        .agent-content h4 {{ color: var(--primary); margin-bottom: 6px; font-size: 0.9rem; }}
        .agent-content p {{ color: var(--text-secondary); line-height: 1.7; font-size: 0.95rem; }}
        .agent-content ul {{ list-style: none; padding-left: 0; }}
        .agent-content li {{ padding: 5px 0; padding-left: 20px; position: relative; color: var(--text); font-size: 0.9rem; }}
        .agent-content li::before {{ content: "✓"; position: absolute; left: 0; color: var(--secondary); font-weight: bold; }}
        .agent-badge {{
            font-size: 0.7rem;
            padding: 2px 8px;
            border-radius: 12px;
            background: rgba(255,255,255,0.25);
            font-weight: 600;
        }}
        .agent-badge.done {{ background: rgba(255,255,255,0.35); }}
        .agent-badge.running {{ background: rgba(255,255,255,0.45); animation: blink 1.5s infinite; }}
        @keyframes blink {{ 0%,100%{{opacity:1}} 50%{{opacity:0.5}} }}
        .reliability-ring {{
            width: 80px; height: 80px; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            font-size: 1.2rem; font-weight: 700; color: #fff;
            margin: 0 auto 12px;
            background: conic-gradient({intro['reliability_color']} {intro['reliability_score']*3.6}deg, #e0e0e0 0deg);
            position: relative;
        }}
        .reliability-ring::before {{
            content: "{intro['reliability_score']}"; position: absolute;
            width: 66px; height: 66px; border-radius: 50%; background: #fff;
            display: flex; align-items: center; justify-content: center;
            color: {intro['reliability_color']};
        }}
        .intro-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
        .footer {{
            text-align: center; padding: 25px; color: var(--text-secondary); font-size: 0.85rem;
            border-top: 1px solid var(--border); margin-top: 30px;
        }}
        @media (max-width: 768px) {{
            .header h1 {{ font-size: 1.6rem; }}
            .agents-grid {{ grid-template-columns: 1fr; }}
            .summary-cards {{ grid-template-columns: repeat(2, 1fr); }}
            .intro-grid {{ grid-template-columns: 1fr; }}
            .step {{ min-width: 100px; font-size: 0.75rem; }}
        }}

        /* 新增样式：展开/收起功能 */
        .content-wrapper {{
            position: relative;
        }}
        .expandable-content {{
            transition: max-height 0.3s ease-in-out;
            position: relative;
            background: #fafafa;
            border-radius: 6px;
            padding: 12px;
            border: 1px solid #e0e0e0;
        }}
        .expandable-content::-webkit-scrollbar {{
            width: 6px;
        }}
        .expandable-content::-webkit-scrollbar-track {{
            background: #f1f1f1;
            border-radius: 3px;
        }}
        .expandable-content::-webkit-scrollbar-thumb {{
            background: #c1c1c1;
            border-radius: 3px;
        }}
        .expandable-content::-webkit-scrollbar-thumb:hover {{
            background: #a8a8a8;
        }}
        .toggle-btn {{
            display: block;
            width: 100%;
            margin-top: 8px;
            padding: 8px 16px;
            background: #e3f2fd;
            color: var(--primary);
            border: none;
            border-radius: 6px;
            font-size: 0.85rem;
            cursor: pointer;
            transition: all 0.2s;
            font-weight: 500;
        }}
        .toggle-btn:hover {{
            background: #bbdefb;
        }}
        .toggle-btn.expanded {{
            background: #fff3e0;
            color: #f57c00;
        }}
        .toggle-btn.expanded:hover {{
            background: #ffe0b2;
        }}
    </style>
    <script>
        function toggleContent(contentId, btn) {{
            const content = document.getElementById(contentId);
            const isExpanded = btn.classList.contains('expanded');

            if (isExpanded) {{
                content.style.maxHeight = content.dataset.originalHeight || '350px';
                btn.classList.remove('expanded');
                btn.innerHTML = '📖 展开全文';
            }} else {{
                // 保存原始高度
                if (!content.dataset.originalHeight) {{
                    content.dataset.originalHeight = content.style.maxHeight;
                }}
                content.style.maxHeight = 'none';
                btn.classList.add('expanded');
                btn.innerHTML = '📕 收起内容';
            }}
        }}

        // 自动滚动到当前运行中的阶段
        document.addEventListener('DOMContentLoaded', function() {{
            const runningStep = document.querySelector('.step.running');
            if (runningStep) {{
                runningStep.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
            }}
        }});
    </script>
</head>
<body>
    <div class="header">
        <h1>🏦 金融分析师多Agent系统</h1>
        <div class="subtitle">{company_name} ({stock_code}) 投资分析报告</div>
        <div class="meta">生成时间: {datetime.now().strftime('%Y年%m月%d日 %H:%M')} | 会话ID: {session_id}{' | 实时监控中（每10秒刷新）' if not is_complete else ''}</div>
    </div>

    <div class="container">
        {complaints_html}

        <!-- Progress Bar -->
        <div class="progress-bar">
            {progress_html}
        </div>

        <!-- Summary Cards -->
        <div class="summary-cards">
            <div class="summary-card" style="border-top: 4px solid {rec_color};">
                <div class="icon">🎯</div>
                <div class="label">最终建议</div>
                <div class="value" style="color:{rec_color};">{decision['recommendation']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid var(--info);">
                <div class="icon">📊</div>
                <div class="label">信心等级</div>
                <div class="value">{decision['confidence']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid var(--danger);">
                <div class="icon">⚠️</div>
                <div class="label">风险等级</div>
                <div class="value">{decision['risk_level']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid var(--secondary);">
                <div class="icon">💰</div>
                <div class="label">建议仓位</div>
                <div class="value">{decision['position']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid #9c27b0;">
                <div class="icon">🚪</div>
                <div class="label">入场区间</div>
                <div class="value">{decision['entry']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid #ff9800;">
                <div class="icon">🎯</div>
                <div class="label">目标价位</div>
                <div class="value">{decision['target']}</div>
            </div>
            <div class="summary-card" style="border-top: 4px solid #607d8b;">
                <div class="icon">🛑</div>
                <div class="label">止损价位</div>
                <div class="value">{decision['stop_loss']}</div>
            </div>
        </div>

        <!-- Company Intro -->
        <div class="section-title">🏢 公司介绍 & 靠谱度评估</div>
        <div class="intro-grid">
            <div class="agent-card">
                <div class="agent-header company">🏢 公司是做什么的</div>
                <div class="agent-content">
                    <h4>主营业务</h4>
                    <p>{intro['business']}</p>
                    <h4>基本信息</h4>
                    <ul>
                        <li>公司全称: {intro['company_name']}</li>
                        <li>所属行业: {intro['industry']}</li>
                        <li>所属市场: {intro['market']}</li>
                        <li>上市日期: {intro['listed_date']}</li>
                        <li>法人代表: {intro['legal_rep']}</li>
                        <li>注册资金: {intro['reg_cap']}</li>
                    </ul>
                </div>
            </div>
            <div class="agent-card">
                <div class="agent-header company">🛡️ 靠谱度评估</div>
                <div class="agent-content" style="text-align:center;">
                    <div class="reliability-ring"></div>
                    <div style="font-size:1.1rem;font-weight:700;color:{intro['reliability_color']};margin-bottom:8px;">{intro['reliability_level']}靠谱度</div>
                    <h4 style="text-align:left;">评估依据</h4>
                    <ul style="text-align:left;">
                        {reliability_reasons_html}
                    </ul>
                </div>
            </div>
        </div>

        <!-- Agent Analysis Grid -->
        <div class="section-title">🤖 多Agent分析结论</div>
        <div class="agents-grid">
            {agent_card("宏观分析师", "🌍", "macro", macro)}
            {agent_card("行业分析师", "🏭", "industry", industry)}
            {agent_card("财务分析师", "💹", "financial", financial)}
            {agent_card("交易员", "📈", "trader", trader)}
            {agent_card("风控官", "🛡️", "risk", risk)}
        </div>

        {debate_section_html}

        {public_news_html}

        <!-- Recent Topics -->
        <div class="topics-section">
            <div class="section-title">💬 最新讨论动态（知识星球）</div>
            {topics_html}
        </div>

        <!-- Investment Decision -->
        <div class="topics-section">
            <div class="section-title">🎯 最终投资决策</div>
            <div class="topic-item" style="border-left-color: {rec_color}; background: #fff8e1;">
                <h4>投资建议: {decision['recommendation']}</h4>
                <div class="topic-content">
                    <p><strong>入场区间:</strong> {decision['entry']} &nbsp;|&nbsp; <strong>目标价位:</strong> {decision['target']} &nbsp;|&nbsp; <strong>止损:</strong> {decision['stop_loss']}</p>
                    <p>详细分析请查看会话目录下的 07_final_decision.md 及各 Agent 报告。</p>
                </div>
            </div>
        </div>
    </div>

    <div class="footer">
        <p>🏦 金融分析师多Agent系统 | 本报告仅供参考，不构成投资建议 | 投资有风险，入市需谨慎</p>
        <p style="margin-top: 8px; font-size: 0.75rem;">生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{' | 自动刷新间隔: 10 秒 | 当前状态: 实时监控中' if not is_complete else ' | 报告已完成'}</p>
    </div>
</body>
</html>
'''
    return html_content


def main():
    import argparse
    parser = argparse.ArgumentParser(description='生成多Agent分析HTML仪表板')
    parser.add_argument('--company', required=True, help='公司名称')
    parser.add_argument('--code', required=True, help='股票代码')
    parser.add_argument('--session-id', required=True, help='会话ID')
    parser.add_argument('--current-phase', default="", help='当前运行阶段（用于监控模式）')
    args = parser.parse_args()

    session_dir = REPORTS_DIR / f"{args.session_id}_{args.company}"
    html_content = generate_html(args.company, args.code, args.session_id, session_dir, current_phase=args.current_phase)

    output_file = session_dir / "dashboard.html"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html_content)

    print(f"✅ HTML仪表板已生成: {output_file}")


if __name__ == "__main__":
    main()
