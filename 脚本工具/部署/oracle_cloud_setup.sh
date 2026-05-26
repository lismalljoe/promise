#!/bin/bash
# Promise 莉莉 · Oracle Cloud 部署脚本
# 在 Oracle ARM VPS (Ubuntu 22.04/24.04) 上执行

set -e

echo "=== Promise 莉莉 · Oracle Cloud 部署 ==="

# 1. 基础环境
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-pip git curl cron

# 2. Node.js 22
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node -v && npm -v

# 3. Claude Code CLI
npm install -g @anthropic-ai/claude-code

# 4. Python 依赖
pip3 install pandas numpy akshare baostock --break-system-packages

# 5. 项目目录
mkdir -p ~/promise
cd ~/promise
git init
git remote add origin https://github.com/YOUR_USERNAME/A股投资.git  # 替换为实际仓库
git pull origin main

# 6. 环境变量 (API Key)
echo 'export ANTHROPIC_API_KEY=sk-ant-api03-YOUR_KEY' >> ~/.bashrc  # 替换为实际Key
source ~/.bashrc

# 7. cron 定时任务
(crontab -l 2>/dev/null; echo "# Promise L1 日线监控：交易日15:30
30 15 * * 1-5 cd ~/promise && bash cron/daily_L1.sh >> ~/promise/logs/L1.log 2>&1

# Promise L2 周度判断：周日20:00
0 20 * * 0 cd ~/promise && bash cron/weekly_L2.sh >> ~/promise/logs/L2.log 2>&1

# Promise 月度决策：每月首周日
0 20 1-7 * 0 cd ~/promise && bash cron/monthly_L3.sh >> ~/promise/logs/L3.log 2>&1

# 每日增量数据更新（盘后）
0 16 * * 1-5 cd ~/promise && python3 脚本工具/数据增量更新.py >> ~/promise/logs/data_update.log 2>&1

# Oracle 闲置防护（每12小时轻量任务）
0 */12 * * * echo \"keepalive $(date)\" >> ~/promise/logs/keepalive.log") | crontab -

# 8. 目录结构
mkdir -p ~/promise/logs ~/promise/数据/个股日线 ~/promise/数据/全市场

# 9. PushPlus 微信推送配置
echo "PUSHPLUS_TOKEN=YOUR_PUSHPLUS_TOKEN" > ~/promise/.env  # 替换为实际Token

echo ""
echo "=== 部署完成 ==="
echo "下一步："
echo "1. 确认 ANTHROPIC_API_KEY 已设置"
echo "2. 确认 Git 仓库已连接"
echo "3. 测试：claude -p '读取CLAUDE.md, 报告身份和当前状态' --permission-mode auto"
echo "4. 检查 cron：crontab -l"
