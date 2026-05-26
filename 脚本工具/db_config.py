"""Promise数据库路径配置 — 迁移SSD时改这里即可"""
import os

# SSD已拔，临时切回D盘
DB_ROOT = "D:/PromiseDB"

# 子目录
DAILY_DIR = os.path.join(DB_ROOT, "tushare/daily")
MF_DIR = os.path.join(DB_ROOT, "tushare/moneyflow")
MINUTE_DIR = os.path.join(DB_ROOT, "baostock/minute")
DECISIONS_DIR = os.path.join(DB_ROOT, "decisions")
LOGS_DIR = os.path.join(DB_ROOT, "logs")

# 确保存在
for d in [DAILY_DIR, MF_DIR, MINUTE_DIR, DECISIONS_DIR, LOGS_DIR]:
    os.makedirs(d, exist_ok=True)

# 决策子目录
POOL_DIR = os.path.join(DECISIONS_DIR, "pool_snapshots")      # 每日候选池
SIGNAL_DIR = os.path.join(DECISIONS_DIR, "trade_signals")     # 交易信号
POSITION_DIR = os.path.join(DECISIONS_DIR, "positions")       # 持仓快照
QUADRANT_DIR = os.path.join(DECISIONS_DIR, "market_quadrant") # 市场象限
BACKTEST_DIR = os.path.join(DECISIONS_DIR, "backtest_runs")   # 回测结果
ENGINE_PARAMS_DIR = os.path.join(DECISIONS_DIR, "engine_params") # 引擎参数版本

for d in [POOL_DIR, SIGNAL_DIR, POSITION_DIR, QUADRANT_DIR, BACKTEST_DIR, ENGINE_PARAMS_DIR]:
    os.makedirs(d, exist_ok=True)
