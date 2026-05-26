#!/bin/bash
# Promise L1 日线监控 · 交易日15:30执行
cd ~/promise

# 判断是否为A股交易日
python3 -c "
import datetime
today = datetime.date.today()
weekday = today.weekday()
if weekday >= 5:
    print('WEEKEND')
    exit(1)
# TODO: 接入节假日判断
print('TRADING_DAY')
" || exit 0

echo "[$(date)] 执行L1日线监控"

claude -p "执行Promise L1日线监控。读取当前持仓，检查异动和回撤，检查熔断级别。仅记录不操作。输出异动记录到 投委会决策/$(date +%Y-%m-%d)/L1日线监控.md" \
  --allowedTools "Read,Bash,Grep,Glob,Write,WebSearch" \
  --permission-mode auto \
  --timeout 600

echo "[$(date)] L1完成"
