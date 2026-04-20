# 金融分析师多Agent系统 - 快速开始

## 系统概览

```
┌──────────────────────────────────────────────────────────────┐
│                   金融分析师多Agent系统                        │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│   信息搜集员 ──┬──► 宏观分析师 ──┐                           │
│      │        ├──► 行业分析师 ──┼──► 交易员 ──┐             │
│      │        └──► 财务分析师 ──┘             ├──► 投资决策  │
│      │                                        │             │
│   [知识星球]                              风险控制师         │
│   [公开渠道]                                                 │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

## 第一步：配置知识星球登录

### 1. 安装依赖
```bash
cd financial_analyst_system
pip install aiohttp playwright
playwright install chromium
```

### 2. 登录知识星球
```bash
python -m tools.zsxq.cli login
```
- 扫码登录后，cookies 自动保存
- 有效期约30天

### 3. 验证登录
```bash
python -m tools.zsxq.cli groups
```
应显示已加入的星球列表

## 第二步：启动多Agent分析

### 命令行方式
```bash
# 创建分析任务
python run_analysis.py --company "贵州茅台" --code "600519.SH"
```

### 编程方式
```python
import asyncio
from tools.zsxq_integration import ZSXQInfoCollector

async def analyze():
    # 1. 搜集知识星球信息
    async with ZSXQInfoCollector() as collector:
        zsxq_data = await collector.search_company("贵州茅台")
        print(zsxq_data["summary"])
    
    # 2. 启动多Agent分析...

asyncio.run(analyze())
```

## 第三步：查看Agent配置

所有Agent配置在 `agents/` 目录：

| Agent | 配置文件 | 功能 |
|-------|---------|------|
| 信息搜集员 | info_collector_v2.md | 集成知识星球 |
| 宏观分析师 | macro_analyst.md | 宏观环境分析 |
| 行业分析师 | industry_analyst.md | 行业分析 |
| 财务分析师 | financial_analyst.md | 财务分析 |
| 交易员 | trader.md | 交易建议 |
| 风险控制师 | risk_controller.md | 风险评估 |
| 主协调器 | orchestrator.md | 统筹决策 |

## 第四步：运行完整分析

### 使用主协调器启动

告诉主协调器：

```
启动金融分析师多Agent系统，分析公司: 贵州茅台 (600519.SH)

执行以下流程:

Phase 1: 信息搜集
- 启动信息搜集员
- 从知识星球搜索"贵州茅台"相关信息
- 从公开渠道搜集新闻、公告、研报
- 输出: 信息摘要报告

Phase 2: 并行分析
- 宏观分析师: 分析白酒行业宏观环境
- 行业分析师: 分析白酒行业竞争格局
- 财务分析师: 分析贵州茅台财务数据

Phase 3: 交易与风控
- 交易员: 基于分析给出交易建议
- 风险控制师: 评估投资风险

Phase 4: 最终决策
- 整合所有报告
- 生成最终投资决策
- 输出完整报告到 reports/ 目录
```

## 知识星球工具使用

### 命令行
```bash
# 搜索公司
python -m tools.zsxq.cli search "宁德时代" -d 90 -o result.json

# 搜索行业
python -m tools.zsxq.cli search "新能源" -d 60
```

### Python API
```python
from tools.zsxq_integration import ZSXQInfoCollector

async with ZSXQInfoCollector() as collector:
    # 搜索公司
    results = await collector.search_company("特斯拉", days=90)
    
    # 搜索行业
    results = await collector.search_industry("人工智能")
    
    # 生成报告
    report = collector.generate_report(results, "report.md")
```

## 文件结构

```
financial_analyst_system/
├── README.md                   # 系统说明
├── QUICK_START.md             # 本文件
├── task_plan.md               # 任务规划
├── run_analysis.py            # 启动脚本
├── agents/                    # Agent配置
│   ├── orchestrator.md       # 主协调器
│   ├── info_collector_v2.md  # 信息搜集员(含知识星球)
│   ├── macro_analyst.md      # 宏观分析师
│   ├── industry_analyst.md   # 行业分析师
│   ├── financial_analyst.md  # 财务分析师
│   ├── trader.md             # 交易员
│   └── risk_controller.md    # 风险控制师
├── tools/                     # 工具模块
│   ├── zsxq/                 # 知识星球工具
│   │   ├── browser_login.py  # 浏览器登录
│   │   ├── search.py         # 搜索功能
│   │   ├── cli.py            # 命令行工具
│   │   └── ...
│   ├── zsxq_integration.py   # 信息搜集员集成
│   └── demo_zsxq.py          # 演示脚本
└── reports/                   # 报告输出目录
```

## 常见问题

### Q: 登录失败怎么办？
A: 
1. 检查网络连接
2. 删除旧cookies: `rm ~/.zsxq/cookies.json`
3. 重新运行: `python -m tools.zsxq.cli login`

### Q: 搜索不到结果？
A:
1. 检查是否已加入相关星球
2. 尝试不同的关键词
3. 扩大搜索时间范围: `-d 180`

### Q: 如何更新Agent配置？
A:
直接编辑 `agents/` 目录下的 `.md` 文件

## 下一步

1. ✅ 配置知识星球登录
2. ✅ 运行 `python tools/demo_zsxq.py` 测试
3. ✅ 阅读 `agents/info_collector_v2.md` 了解集成方式
4. 🚀 启动多Agent分析
