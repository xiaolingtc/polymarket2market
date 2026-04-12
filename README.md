# Polymarket2Market

验证 Polymarket 预测市场与美股/加密货币二级市场之间的 **领先-滞后（lead-lag）关系**。

核心问题：Polymarket 的合约价格变动是否先于（或滞后于）对应的股票/加密货币价格变动？

## 分析方法

| 方法 | 作用 |
|------|------|
| **交叉相关（Cross-Correlation）** | 在不同时间偏移量下计算两个收益率序列的 Pearson 相关系数，找到相关性最强的滞后期 |
| **格兰杰因果检验（Granger Causality）** | 统计检验一个序列的历史值是否显著提升对另一个序列的预测能力 |
| **滚动相关（Rolling Correlation）** | 观察相关性随时间的变化，发现结构性转变 |

## 安装

```bash
pip install -r requirements.txt
```

## 快速开始

### 1. 发现 Polymarket 上的相关市场

```bash
python run_analysis.py discover bitcoin btc
```

输出会列出匹配的 Polymarket 市场及其 CLOB Token ID。

### 2. 运行已知市场对的分析

```bash
# 分析 Bitcoin 相关的 Polymarket 市场 vs BTC 现货 + IBIT/MSTR/COIN 股票
python run_analysis.py known bitcoin --token-id <YES_TOKEN_ID> --days 30
```

### 3. 自定义分析（任意 Polymarket 合约 vs 任意资产）

```bash
# vs 加密货币
python run_analysis.py custom <TOKEN_ID> crypto bitcoin --days 30

# vs 美股
python run_analysis.py custom <TOKEN_ID> stock SPY --days 30
```

### 4. 扫描所有预配置市场对

```bash
python run_analysis.py scan
```

## 在 Python 中使用

```python
from polymarket2market.pipeline import Pipeline

pipeline = Pipeline()

# 发现市场
markets = pipeline.discover_polymarket_tokens(["bitcoin", "btc"])
token_id = markets[0]["tokens"]["yes"]

# 运行分析
results = pipeline.run_known_pair("bitcoin", token_id=token_id, days=30)
```

或者手动控制每一步：

```python
from polymarket2market.fetchers import PolymarketFetcher, CryptoFetcher
from polymarket2market.analysis.correlation import CorrelationAnalyzer

poly = PolymarketFetcher()
crypto = CryptoFetcher()
analyzer = CorrelationAnalyzer()

# 获取数据
poly_prices = poly.get_full_price_history(token_id, start_ts=...)
btc_prices = crypto.get_close_series("bitcoin", days=30)

# 对齐 + 分析
aligned = analyzer.align_series(poly_prices, btc_prices, resample="1h")
result = analyzer.analyse(poly_prices, btc_prices, max_lag=72)

# 解读结果
print(analyzer.summarise(result))
# best_lag > 0 → Polymarket 领先市场
# best_lag < 0 → 市场领先 Polymarket
```

## 输出解读

- **best_lag = +N**: Polymarket 价格变动领先二级市场 N 个周期（小时）
- **best_lag = -N**: 二级市场价格变动领先 Polymarket N 个周期
- **best_lag = 0**: 两者同步变动
- **Granger p < 0.05**: 统计显著的因果关系（一个序列能预测另一个）

## 预配置的市场对

| 类别 | Polymarket 关键词 | 加密货币 | 美股/ETF |
|------|-------------------|----------|----------|
| Bitcoin | bitcoin, btc | BTC | IBIT, MSTR, COIN |
| Ethereum | ethereum, eth | ETH | ETHA |
| 美联储利率 | fed, fomc, interest rate | BTC | SPY, QQQ, TLT |
| 经济衰退 | recession, gdp | BTC | SPY, VIX |
| 关税政策 | tariff, trade war | BTC | SPY, EEM, FXI |

## 项目结构

```
polymarket2market/
├── polymarket2market/
│   ├── fetchers/
│   │   ├── polymarket.py   # Polymarket CLOB/Gamma API
│   │   ├── stock.py        # yfinance 美股数据
│   │   └── crypto.py       # CoinGecko 加密货币数据
│   ├── analysis/
│   │   ├── correlation.py  # 交叉相关、格兰杰因果、滚动相关
│   │   └── visualize.py    # 可视化图表生成
│   ├── config.py           # API 端点和默认参数
│   └── pipeline.py         # 高层管道，串联所有组件
├── examples/
│   └── quickstart.py       # 快速上手示例
├── run_analysis.py          # CLI 入口
└── requirements.txt
```

## 数据来源

- **Polymarket**: CLOB API (`clob.polymarket.com`) + Gamma API (`gamma-api.polymarket.com`)，公开免费
- **美股**: Yahoo Finance（通过 `yfinance`），免费
- **加密货币**: CoinGecko 公开 API，免费（有速率限制）
