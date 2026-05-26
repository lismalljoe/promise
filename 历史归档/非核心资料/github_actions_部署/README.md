# Promise 机构 · GitHub Actions 部署

## 原理

```
你的电脑（关机也没关系）
        ↓ 做交易时推送持仓到GitHub
GitHub仓库（24小时在线）
        ↓ GitHub Actions 定时执行
Python脚本 → 拉行情 → 生成日报 → 发邮件到 163
```

## 设置步骤

### 第1步：创建 GitHub 仓库

1. 打开 https://github.com → 注册/登录
2. 点击 New Repository → 仓库名 `promise-investment`
3. **选 Private（私密）**
4. 创建

### 第2步：上传代码

```bash
cd C:\Users\Administrator\Desktop\A股投资
git init
git add .
git commit -m "Promise机构初始化"
git branch -M main
git remote add origin https://github.com/你的用户名/promise-investment.git
git push -u origin main
```

### 第3步：设置邮箱授权码（Secret）

1. GitHub 仓库 → Settings → Secrets and variables → Actions
2. New repository secret
3. Name: `MAIL_AUTH_CODE`
4. Value: 你的163授权码

### 第4步：启用 Actions

- 把 `.github/workflows/daily-report.yml` 推送到仓库
- GitHub 会自动识别并开始定时执行

### 第5步：交易后更新持仓

每次交易后：
```bash
cd C:\Users\Administrator\Desktop\A股投资
git add 当前持仓.json 决策日志.md
git commit -m "更新持仓"
git push
```

GitHub Actions 下次执行时会读取最新的持仓数据。
