# 金融分析师多Agent系统

一个基于 Agent Teams 架构的全自动化投资分析系统，通过6个专业Agent的协作，完成从信息搜集到投资决策的全流程分析。

## 系统架构

```
                    投资决策者 (Orchestrator)
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
        ▼                  ▼                  ▼
  信息搜集员        三大分析师(并行)      交易风控(并行)
  (InfoCollector)   ├─ 宏观分析师       ├─ 交易员
                    ├─ 行业分析师       └─ 风险控制师
                    └─ 财务分析师
```

## Agent 职责

| Agent | 职责 | 输出 |
|-------|------|------|
| **信息搜集员** | 全网搜索公司新闻、公告、研报、舆情 | 信息摘要报告 |
| **宏观分析师** | 分析宏观经济、政策、利率汇率 | 宏观环境评级 |
| **行业分析师** | 分析行业景气度、竞争格局 | 行业评级报告 |
| **财务分析师** | 分析财报、估值、盈利能力 | 财务健康评分 |
| **交易员** | 技术面分析、入场时机判断 | 交易建议书 |
| **风险控制师** | 风险评估、止损点设定 | 风险评估报告 |

## 快速开始

### 1. 查看系统信息
```bash
python run_analysis.py --list-agents
```

### 2. 创建分析任务
```bash
# A股分析
python run_analysis.py --company "贵州茅台" --code "600519.SH" --market CN

# 美股分析
python run_analysis.py --company "Apple" --code "AAPL" --market US

# 港股分析
python run_analysis.py --company "腾讯控股" --code "0700.HK" --market HK
```

### 3. 启动多Agent分析

使用主协调器启动Agent Teams：

```
启动金融分析师多Agent系统，分析公司: 贵州茅台 (600519.SH)

Phase 1: 启动信息搜集员，搜集贵州茅台的全网信息
Phase 2: 并行启动宏观分析师、行业分析师、财务分析师
Phase 3: 并行启动交易员和风险控制师
Phase 4: 整合所有报告，生成最终投资决策

报告保存目录: reports/20260402_181633_贵州茅台
```

## 工作流程

### Phase 1: 信息搜集 (优先级P0)
- 启动信息搜集员
- 搜集公司基本信息、新闻、研报、舆情
- 输出信息摘要报告

### Phase 2: 并行分析 (优先级P1)
收到信息摘要后，并行启动：
- **宏观分析师**: 分析经济周期、货币政策、地缘政治
- **行业分析师**: 分析行业生命周期、竞争格局、技术趋势
- **财务分析师**: 分析三大报表、盈利能力、估值水平

### Phase 3: 交易与风控 (优先级P2)
三大分析完成后，并行启动：
- **交易员**: 技术面分析、入场时机、仓位管理
- **风险控制师**: 全面风险评估、风险收益比、最终建议

### Phase 4: 最终决策
- 整合所有Agent报告
- 综合评分并给出最终建议
- 生成完整投资分析报告

## 文件结构

```
financial_analyst_system/
├── README.md                     # 本文件
├── task_plan.md                  # 任务规划
├── run_analysis.py              # 启动脚本
├── agents/                       # Agent配置文件
│   ├── orchestrator.md          # 投资决策者(主协调器)
│   ├── info_collector.md        # 信息搜集员
│   ├── macro_analyst.md         # 宏观分析师
│   ├── industry_analyst.md      # 行业分析师
│   ├── financial_analyst.md     # 财务分析师
│   ├── trader.md                # 交易员
│   └── risk_controller.md       # 风险控制师
├── reports/                      # 分析报告输出目录
│   └── {session_id}_{company}/
│       ├── session.json         # 会话信息
│       ├── info_report.md       # 信息搜集报告
│       ├── macro_report.md      # 宏观分析报告
│       ├── industry_report.md   # 行业分析报告
│       ├── financial_report.md  # 财务分析报告
│       ├── trader_report.md     # 交易建议书
│       ├── risk_report.md       # 风险评估报告
│       └── final_decision.md    # 最终投资决策
└── templates/                    # 报告模板
```

## 决策机制

### 评分权重
| Agent | 决策权重 | 否决权 |
|-------|----------|--------|
| 宏观分析师 | 15% | 宏观极差时可否决 |
| 行业分析师 | 20% | 行业衰退时可否决 |
| 财务分析师 | 25% | 财务造假时可否决 |
| 交易员 | 20% | 无 |
| 风险控制师 | 20% | 风险过高时可否决 |

### 投资决策矩阵
| 综合评分 | 风险等级 | 建议操作 |
|----------|----------|----------|
| ≥80分 | 低风险 | 买入 |
| 70-79分 | 中低风险 | 买入（轻仓）|
| 60-69分 | 中等风险 | 观望 |
| 50-59分 | 中高风险 | 观望或卖出 |
| <50分 | 高风险 | 拒绝买入 |

## 依赖的技能

本系统需要以下 skills：
- `agent-teams-playbook`: Agent Teams 编排手册
- `planning-with-files`: 基于文件的规划管理
- `web-research`: 网络调研
- `baidu-search`: 百度搜索 (可选)

## 注意事项

1. **这不是投资建议**: AI生成的分析报告仅供参考，不构成投资建议
2. **数据时效性**: 网络搜索的数据可能存在延迟，重要决策请核实最新信息
3. **市场风险**: 投资有风险，入市需谨慎
4. **模型限制**: AI分析存在局限性，不能替代专业投资顾问

## 进阶使用

### 自定义Agent配置
编辑 `agents/*.md` 文件，修改：
- 输出格式
- 分析维度
- 评分标准
- 决策权重

### 批量分析
```bash
# 创建批量分析任务文件
cat > batch_tasks.txt << EOF
贵州茅台,600519.SH,CN
宁德时代,300750.SZ,CN
Apple,AAPL,US
EOF

# 循环启动分析
while IFS=',' read -r company code market; do
    python run_analysis.py --company "$company" --code "$code" --market "$market"
done < batch_tasks.txt
```

## 许可证

MIT License
