# Polymarket2Market

持续监控 Polymarket 预测市场与美股/加密货币二级市场之间的 **领先-滞后（lead-lag）关系**。

**全自动运行**：自动发现价值对 → 每15分钟拉取数据 → 运行分析 → 输出交易信号。不需要手动输入任何 token ID。

## 快速开始（一行启动）

```bash
pip install -r requirements.txt

# 启动持续监控（每15分钟一个周期）
python -m polymarket2market

# 或者只跑一次看效果
python -m polymarket2market --once
```

系统会自动：
1. 扫描 Polymarket 上所有与金融市场相关的活跃合约
2. 通过关键词+正则匹配，找到对应的美股/ETF/加密货币
3. 拉取双方价格历史，运行交叉相关和格兰杰因果检验
4. 输出信号报告到终端和 `reports/` 目录

## 自动发现机制

系统通过 **模式匹配规则** 自动识别 Polymarket 合约与金融资产的对应关系：

| 规则 | Polymarket 匹配模式 | 自动关联资产 |
|------|---------------------|-------------|
| BTC 价格 | "bitcoin price above/below $..." | BTC, IBIT, MSTR, COIN |
| ETH 价格 | "ethereum above/below..." | ETH, ETHA |
| SOL 价格 | "solana price..." | SOL |
| 美联储利率 | "fed rate cut/hike", "fomc" | SPY, QQQ, TLT, BTC |
| 经济衰退 | "recession", "gdp negative" | SPY, TLT, GLD, BTC |
| 通胀/CPI | "inflation above/below", "cpi" | SPY, TLT, GLD, BTC |
| 关税 | "tariff", "trade war" | SPY, EEM, FXI, BTC |
| 股指 | "S&P 500 above/below" | SPY, QQQ, IWM |
| 科技股 | "Tesla/Apple/Nvidia stock..." | TSLA, AAPL, NVDA 等 |
| 原油 | "oil price", "crude", "opec" | USO, XLE |
| 地缘政治 | "war", "ceasefire" + 国家名 | SPY, GLD, USO, BTC |

每个周期扫描 **30+ 个关键词**，自动发现数十到上百个有效价值对。

## 调度器参数

```bash
python -m polymarket2market \
    --interval 900        \  # 每900秒（15分钟）运行一次
    --lookback 14         \  # 分析最近14天的价格历史
    --max-pairs 50        \  # 每周期最多分析50个价值对
    --rescan-every 4      \  # 每4个周期（~1小时）重新扫描市场
    --db data.db          \  # SQLite 数据库路径
    --reports reports/       # 报告输出目录
```

## 信号输出示例

```
==============================================================================
  POLYMARKET → MARKET SIGNAL REPORT
  2026-04-12 14:30:00 UTC  |  Cycle #3
==============================================================================

  ★ STRONG SIGNALS:
    [  STRONG] ▲     BTC/USD | lag=+5h r=+0.42 granger=YES | Polymarket ↑+2.3% → expect BTC/USD to follow UP

  ◆ MODERATE SIGNALS:
    [MODERATE] ▼ SPY (S&P 500) | lag=+3h r=-0.28 granger=YES | Polymarket ↓-1.5% → expect SPY to follow DOWN

  Tracked pairs: 47
  Signals this cycle: 2 (strong=1, moderate=1, weak=0)
==============================================================================
```

每个信号包含：
- **方向**：▲ 看涨 / ▼ 看跌
- **强度**：strong (|r|≥0.4 且 Granger 显著) / moderate / weak
- **lag**：正数 = Polymarket 领先市场 N 小时，负数 = 市场领先
- **Granger**：是否通过格兰杰因果检验 (p < 0.05)

## 分析方法

| 方法 | 作用 |
|------|------|
| **交叉相关（Cross-Correlation）** | 在 -48h 到 +48h 偏移量下计算收益率的 Pearson 相关系数 |
| **格兰杰因果检验（Granger Causality）** | 双向检验：Polymarket→市场 和 市场→Polymarket |
| **滚动相关（Rolling Correlation）** | 24 期滚动窗口，追踪相关性随时间的变化 |

## 数据持久化（SQLite）

所有数据自动存入 SQLite 数据库：

```python
from polymarket2market.store import Store

store = Store("polymarket2market.db")

# 查看最近24小时的信号
signals = store.get_recent_signals(hours=24)

# 查看某个价值对的 lead-lag 趋势变化
trend = store.get_lag_trend(condition_id, "SPY", limit=100)

# 查看所有已发现的价值对
pairs = store.get_active_pairs()
```

三张表：
- `discovered_pairs` — 自动发现的所有价值对
- `analysis_runs` — 每次分析的完整结果（lag、相关系数、Granger p 值）
- `signals` — 检测到的所有信号及其细节

## 手动分析（可选）

除了自动调度器，也可以手动运行：

```bash
# 搜索 Polymarket 市场
python run_analysis.py discover bitcoin btc

# 已知市场对分析
python run_analysis.py known bitcoin --token-id <TOKEN_ID> --days 30

# 自定义分析
python run_analysis.py custom <TOKEN_ID> crypto bitcoin --days 30
```

## 项目结构

```
polymarket2market/
├── polymarket2market/
│   ├── __main__.py         # python -m 入口
│   ├── scheduler.py        # 15分钟定时调度器
│   ├── discovery.py        # 自动发现价值对（关键词+正则匹配）
│   ├── signals.py          # 信号检测与分类
│   ├── store.py            # SQLite 持久化存储
│   ├── pipeline.py         # 手动分析管道
│   ├── config.py           # API 端点和默认参数
│   ├── fetchers/
│   │   ├── polymarket.py   # Polymarket CLOB/Gamma API
│   │   ├── stock.py        # yfinance 美股数据
│   │   └── crypto.py       # CoinGecko 加密货币数据
│   └── analysis/
│       ├── correlation.py  # 交叉相关、格兰杰因果、滚动相关
│       └── visualize.py    # 可视化图表生成
├── examples/
│   └── quickstart.py       # 快速上手示例
├── run_analysis.py          # CLI 手动分析入口
├── reports/                 # 信号报告自动输出目录
└── requirements.txt
```

## 数据来源

- **Polymarket**: CLOB API + Gamma API，公开免费
- **美股**: Yahoo Finance（`yfinance`），免费
- **加密货币**: CoinGecko 公开 API，免费（有速率限制）
