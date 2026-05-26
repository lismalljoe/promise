/**
 * Promise v3.2 体系 · 2021年日线模拟
 * =================================
 * 每日收盘价评分 + v3.2修正 + 闸门
 * 每周五调仓，闸门触发次日响应
 * 初始资金: ¥20,000（独立起始）
 */
const fs = require('fs');
const path = require('path');

// ============================================================
// 0. 配置
// ============================================================
const INITIAL_CAPITAL = 20000.0;
const SINGLE_ETF_CAP_A = 0.30;
const SINGLE_ETF_CAP_NONA = 0.25;
const POSITION_TARGET = 0.50;
const TRADING_COST_PCT = 0.0005;

const ETF_DEFS = {
    "159915": { name: "创业板", type: "A", availableFrom: "2021-01-01" },
    "512660": { name: "军工",   type: "A", availableFrom: "2021-01-01" },
    "518880": { name: "黄金",   type: "nonA", availableFrom: "2021-01-01" },
    "515030": { name: "新能源车", type: "A", availableFrom: "2021-03-01" },
    "159819": { name: "人工智能", type: "A", availableFrom: "2021-02-01" },
    "159992": { name: "创新药",  type: "A", availableFrom: "2021-10-01" },
    "588000": { name: "科创50",  type: "A", availableFrom: "2021-11-01" },
    "515790": { name: "光伏",    type: "A", availableFrom: "2021-12-01" },
};

const DATA_DIR = path.join(
    process.env.HOME || process.env.USERPROFILE,
    '.claude/projects/C--Users-Administrator-Desktop-A---/244638ac-6344-4784-bfd4-1f08dc382548/tool-results'
);

const FILE_MAP = {
    "159915": "mcp-stock-sdk-get_history_kline-1779353706740.txt",
    "512660": "mcp-stock-sdk-get_history_kline-1779353744173.txt",
    "518880": "mcp-stock-sdk-get_history_kline-1779353743936.txt",
    "515030": "mcp-stock-sdk-get_history_kline-1779353743924.txt",
    "159819": "mcp-stock-sdk-get_history_kline-1779353706815.txt",
    "159992": "mcp-stock-sdk-get_history_kline-1779353706895.txt",
    "588000": "mcp-stock-sdk-get_history_kline-1779353744215.txt",
    "515790": "mcp-stock-sdk-get_history_kline-1779353744224.txt",
};

// ============================================================
// 1. 加载数据
// ============================================================
function loadETFData(code) {
    const filepath = path.join(DATA_DIR, FILE_MAP[code]);
    const raw = JSON.parse(fs.readFileSync(filepath, 'utf8'));
    raw.sort((a, b) => a.date.localeCompare(b.date));
    return raw.filter(r => r.date.startsWith('2021'));
}

function loadAll() {
    const etfData = {};
    for (const [code, filename] of Object.entries(FILE_MAP)) {
        console.log(`  加载 ${code} ${ETF_DEFS[code].name}...`);
        const data = loadETFData(code);
        if (data.length > 0) {
            etfData[code] = data;
            console.log(`    -> ${data.length} 条日线, ${data[0].date} ~ ${data[data.length-1].date}`);
        } else {
            console.log(`    -> 无2021年数据!`);
        }
    }
    return etfData;
}

// ============================================================
// 2. 指标计算
// ============================================================
function calcMA(arr, period) {
    if (arr.length < period) return null;
    return arr.slice(-period).reduce((a, b) => a + b, 0) / period;
}

function calc52wPosition(closes, highs, lows) {
    const lookback = Math.min(252, closes.length);
    const recentCloses = closes.slice(-lookback);
    const recentHighs = highs.slice(-lookback);
    const recentLows = lows.slice(-lookback);
    const high52w = Math.max(...recentHighs);
    const low52w = Math.min(...recentLows);
    const close = closes[closes.length - 1];
    if (high52w === low52w) return 50.0;
    return (close - low52w) / (high52w - low52w) * 100;
}

function computeIndicators(data) {
    const result = [];
    const closes = [], highs = [], lows = [], volumes = [];

    for (const row of data) {
        closes.push(row.close);
        highs.push(row.high);
        lows.push(row.low);
        volumes.push(row.volume);

        const ma5 = calcMA(closes, 5);
        const ma20 = calcMA(closes, 20);
        const ma60 = calcMA(closes, 60);
        const volMA20 = calcMA(volumes, 20);
        const pos52w = calc52wPosition(closes, highs, lows);
        const volRatio = volMA20 ? row.volume / volMA20 : 1.0;

        // 4周量比 (20日avg vs 60日avg)
        let volRatio4w = 1.0;
        if (volumes.length >= 20) {
            const recent20 = volumes.slice(-20).reduce((a, b) => a + b, 0) / 20;
            const lookback60 = Math.min(60, volumes.length);
            const avg60 = volumes.slice(-lookback60).reduce((a, b) => a + b, 0) / lookback60;
            volRatio4w = avg60 > 0 ? recent20 / avg60 : 1.0;
        }

        const lookback = Math.min(252, closes.length);
        const high52w = Math.max(...highs.slice(-lookback));
        const low52w = Math.min(...lows.slice(-lookback));

        result.push({
            ...row,
            ma5, ma20, ma60,
            pos52w,
            volMA20, volRatio, volRatio4w,
            high52w, low52w
        });
    }
    return result;
}

// ============================================================
// 3. v3.2 七维评分
// ============================================================
function scoreTrend(ind) {
    const { ma5, ma20, ma60, close } = ind;
    if (ma5 === null || ma20 === null) return 12;
    if (ma60 && ma5 > ma20 && ma20 > ma60 && close > ma5) return 23;
    if (ma5 > ma20) return 20;
    if (ma60 && ma5 > ma60 && ma5 > ma20) return 18;
    if (ma20 > 0 && Math.abs(ma5 - ma20) / ma20 < 0.02) return 14;
    if (ma5 < ma20 && (!ma60 || ma5 > ma60)) return 10;
    if (ma60 && ma5 < ma20 && ma20 < ma60) return 5;
    if (ma60 && ma5 < ma20 && ma20 < ma60 && close < ma5) return 3;
    return 10;
}

function scoreFundFlow(ind) {
    const r = ind.volRatio4w;
    if (r > 1.5) return 23;
    if (r > 1.3) return 20;
    if (r > 1.1) return 17;
    if (r > 0.9) return 14;
    if (r > 0.7) return 11;
    if (r > 0.5) return 7;
    return 3;
}

function scoreValuation(ind) {
    const pos = ind.pos52w;
    if (pos < 10) return 15;
    if (pos < 20) return 13;
    if (pos < 30) return 11;
    if (pos < 40) return 9;
    if (pos < 50) return 7;
    if (pos < 65) return 5;
    if (pos < 80) return 3;
    if (pos < 90) return 1;
    return 0;
}

function scorePolicySector(dateStr, etfName) {
    const m = parseInt(dateStr.substring(5, 7));
    if (etfName === "创业板") {
        if (m <= 2) return 12; else if (m <= 5) return 12;
        else if (m <= 8) return 9; else if (m <= 10) return 11;
        else return 12;
    }
    if (etfName === "军工") return 13;
    if (etfName === "黄金") {
        if (m <= 3) return 9; else if (m <= 6) return 10;
        else if (m <= 9) return 8; else return 10;
    }
    if (etfName === "新能源车") {
        if (m <= 2) return 14; else if (m <= 6) return 14;
        else if (m <= 9) return 13; else return 14;
    }
    if (etfName === "人工智能") {
        if (m <= 2) return 12; else if (m <= 6) return 12;
        else if (m <= 9) return 10; else return 12;
    }
    if (etfName === "创新药") {
        if (m <= 2) return 11; else if (m <= 6) return 10;
        else if (m <= 9) return 8; else return 10;
    }
    if (etfName === "科创50") return 13;
    if (etfName === "光伏") return 14;
    return 10;
}

function scoreRotation(ind) {
    const pos = ind.pos52w;
    if (pos > 70) return 7;
    if (pos < 30) return 8;
    return 5;
}

function scoreSentiment(dateStr) {
    const m = parseInt(dateStr.substring(5, 7));
    if (m === 1) return 4;
    if (m === 2) return 2;
    if (m === 3) return 1;
    if (m <= 5) return 3;
    if (m <= 7) return 3;
    if (m === 8) return 1;
    if (m <= 10) return 3;
    if (m === 11) return 2;
    return 3;
}

function scoreExternalRisk(dateStr) {
    const m = parseInt(dateStr.substring(5, 7));
    if (m <= 2) return 3;
    if (m <= 3) return 2;
    if (m <= 7) return 4;
    if (m <= 8) return 3;
    if (m <= 10) return 3;
    if (m === 11) return 2;
    return 3;
}

function scoreETF_A(ind, etfName, dateStr) {
    const trend = scoreTrend(ind);
    const fund = scoreFundFlow(ind);
    const val = scoreValuation(ind);
    const policy = scorePolicySector(dateStr, etfName);
    const rotation = scoreRotation(ind);
    const sentiment = scoreSentiment(dateStr);
    const external = scoreExternalRisk(dateStr);
    const total = trend + fund + val + policy + rotation + sentiment + external;
    return {
        trend, fund, valuation: val, policy, rotation, sentiment, external, total,
        pos52w: ind.pos52w, volRatio4w: ind.volRatio4w,
        ma5: ind.ma5, ma20: ind.ma20, ma60: ind.ma60, close: ind.close
    };
}

function scoreETF_Gold(ind, dateStr) {
    const trend = scoreTrend(ind) * 30 / 25;
    const fund = scoreFundFlow(ind);
    const val = scoreValuation(ind) * 25 / 15;
    const sentiment = scoreSentiment(dateStr) * 10 / 5;
    const external = scoreExternalRisk(dateStr) * 10 / 5;
    const total = trend + fund + val + sentiment + external;
    return {
        trend: Math.round(trend * 10) / 10,
        fund: Math.round(fund * 10) / 10,
        valuation: Math.round(val * 10) / 10,
        policy: 0, rotation: 0,
        sentiment: Math.round(sentiment * 10) / 10,
        external: Math.round(external * 10) / 10,
        total: Math.round(total * 10) / 10,
        pos52w: ind.pos52w, volRatio4w: ind.volRatio4w,
        ma5: ind.ma5, ma20: ind.ma20, ma60: ind.ma60, close: ind.close
    };
}

// ============================================================
// 4. v3.2 修正规则
// ============================================================
function applyV32Corrections(score) {
    let total = score.total;
    const pos = score.pos52w;
    const val = score.valuation;
    const fund = score.fund;
    const policy = score.policy || 0;
    const sentiment = score.sentiment;
    const external = score.external;
    const volRatio = score.volRatio4w || 1.0;
    let bonus = 0;
    const corrections = [];

    // 修正1: 估值0限制器
    if (pos > 90 && total > 60) {
        const excess = total - 60;
        bonus -= excess;
        corrections.push(`估值0限制:${total.toFixed(0)}→60`);
        total = 60;
    }

    // 修正2: 双底超配
    if (val >= 12 && fund >= 18 && total < 60) {
        bonus += 15;
        corrections.push('双底超配+15');
    }

    // 修正3: 底部趋势降权
    if (pos < 20 && val >= 12) {
        const trendDiscount = Math.min(6, score.trend);
        bonus += trendDiscount * 0.5;
        corrections.push(`底部趋势降权+${(trendDiscount*0.5).toFixed(0)}`);
    }

    // 修正4: 情绪反转
    if (sentiment <= 1 && val >= 12) {
        bonus += 3;
        corrections.push('情绪反转+3');
    }

    // 修正5: 外部冲击修正
    if (external <= 1.5 && policy >= 10) {
        bonus += 10;
        corrections.push('外部冲击修正+10');
    }

    // 修正8: 底部卖压衰竭
    if (pos < 20 && volRatio < 0.85) {
        bonus += 8;
        corrections.push('卖压衰竭+8');
    }

    const finalTotal = Math.min(100, Math.max(5, total + bonus));
    score.corrections = corrections;
    score.bonus = bonus;
    score.finalTotal = Math.round(finalTotal * 10) / 10;
    return score;
}

// ============================================================
// 5. 闸门检查
// ============================================================
function checkGates(score, ind) {
    const pos = score.pos52w;
    const external = score.external;
    const policy = score.policy || 0;
    const close = ind.close;
    const low52w = ind.low52w || 0;
    const ma5 = score.ma5;
    const ma20 = score.ma20;
    const gates = {};
    let cap = 1.0;
    let minPos = 0.0;

    if (external <= 0.5) {
        cap = Math.min(cap, 0.30);
        gates['A'] = '上限30%';
    } else if (external <= 1.5) {
        cap = Math.min(cap, 0.50);
        gates['A'] = '上限50%';
    }
    if (pos < 10) {
        minPos = Math.max(minPos, 0.30);
        gates['B'] = '下限30%';
    }
    if (pos > 95 && ma5 && ma20 && ma5 < ma20 && policy < 6) {
        cap = Math.min(cap, 0.40);
        gates['C'] = '上限40%';
    }
    if (low52w > 0 && close < low52w * 0.99) {
        cap = 0.0;
        gates['D'] = '空仓!';
    }
    if (pos > 85) {
        cap = Math.min(cap, 0.40);
        gates['E'] = '上限40%';
    }

    score.gates = gates;
    score.gateCap = cap;
    score.gateMinPos = minPos;
    return score;
}

// ============================================================
// 6. 调仓决策
// ============================================================
function decidePosition(score, totalNav) {
    const fs = score.finalTotal;
    const cap = score.gateCap;
    const minPosRatio = score.gateMinPos;
    const etfMaxPct = 0.30;

    let targetPct;
    if (fs >= 75) targetPct = 0.80;
    else if (fs >= 60) targetPct = 0.65;
    else if (fs >= 45) targetPct = 0.50;
    else if (fs >= 30) targetPct = 0.30;
    else targetPct = 0.10;

    targetPct = Math.min(targetPct, cap, etfMaxPct);
    targetPct = Math.max(targetPct, minPosRatio);
    return { amount: totalNav * targetPct, pct: targetPct };
}

function generateWeeklyTrades(holdings, allScores, cash, totalNav, dateStr) {
    const trades = [];

    // D闸门强制清仓
    for (const [code, score] of Object.entries(allScores)) {
        if (score.gates && score.gates['D'] && holdings[code]) {
            const price = score.close;
            const shares = holdings[code].shares;
            const cost = shares * price * 100 * (1 - TRADING_COST_PCT);
            trades.push({
                code, name: ETF_DEFS[code].name,
                action: 'SELL', shares, price,
                amount: cost, reason: '闸门D强制清仓'
            });
        }
    }

    // 计算目标仓位
    const targets = {};
    for (const [code, score] of Object.entries(allScores)) {
        targets[code] = decidePosition(score, totalNav);
        targets[code].score = score.finalTotal;
    }

    // 总额约束
    let totalTarget = 0;
    for (const t of Object.values(targets)) totalTarget += t.amount;
    if (totalTarget > totalNav * 0.85) {
        const scale = (totalNav * 0.85) / totalTarget;
        for (const t of Object.values(targets)) {
            t.amount *= scale;
            t.pct *= scale;
        }
    }

    // 生成买卖订单
    for (const [code, t] of Object.entries(targets)) {
        const score = allScores[code];
        if (!score) continue;
        const price = score.close;
        const targetShares = Math.floor(t.amount / (price * 100));
        const currentShares = holdings[code] ? holdings[code].shares : 0;
        const shareDiff = targetShares - currentShares;

        if (shareDiff > 0 && score.finalTotal >= 50) {
            if (!holdings[code] && score.finalTotal < 50) continue;
            trades.push({
                code, name: ETF_DEFS[code].name,
                action: 'BUY', shares: shareDiff, price,
                amount: shareDiff * price * 100 * (1 + TRADING_COST_PCT),
                reason: `评分${score.finalTotal.toFixed(0)} ${score.corrections.join(' ')}`
            });
        } else if (shareDiff < 0 && score.finalTotal < 40) {
            let sellShares = Math.min(-shareDiff, currentShares);
            if (sellShares === 0 && t.pct < 0.30 && currentShares > 0) {
                const currentPct = currentShares * price * 100 / totalNav;
                if (currentPct > t.pct * 1.2) {
                    sellShares = Math.max(1, Math.floor((currentPct - t.pct) * totalNav / (price * 100)));
                }
            }
            if (sellShares > 0) {
                trades.push({
                    code, name: ETF_DEFS[code].name,
                    action: 'SELL', shares: sellShares, price,
                    amount: sellShares * price * 100 * (1 - TRADING_COST_PCT),
                    reason: `评分${score.finalTotal.toFixed(0)}触发减仓`
                });
            }
        }
    }

    return trades;
}

// ============================================================
// 7. 主模拟循环
// ============================================================
function runSimulation(etfDataAll) {
    // 收集所有交易日
    const allDates = new Set();
    for (const data of Object.values(etfDataAll)) {
        for (const row of data) allDates.add(row.date);
    }
    const sortedDates = [...allDates].sort();

    // 计算指标
    console.log("\n正在计算技术指标...");
    const etfIndicators = {};
    for (const [code, data] of Object.entries(etfDataAll)) {
        etfIndicators[code] = computeIndicators(data);
        console.log(`  ${code} ${ETF_DEFS[code].name}: ${etfIndicators[code].length}条`);
    }

    // 创建日期索引
    const dateIndicators = {};
    for (const [code, inds] of Object.entries(etfIndicators)) {
        const availFrom = ETF_DEFS[code].availableFrom;
        for (const ind of inds) {
            if (ind.date >= availFrom) {
                if (!dateIndicators[ind.date]) dateIndicators[ind.date] = {};
                dateIndicators[ind.date][code] = ind;
            }
        }
    }

    // 模拟状态
    let cash = INITIAL_CAPITAL;
    const holdings = {};
    const tradeLog = [];
    const navHistory = [];
    const dailyScoresLog = [];
    let peakNav = INITIAL_CAPITAL;
    let maxDrawdown = 0;
    let totalTrades = 0;

    console.log(`\n开始模拟, 共${sortedDates.length}个交易日...`);

    for (let i = 0; i < sortedDates.length; i++) {
        const dateStr = sortedDates[i];
        if (!dateIndicators[dateStr]) continue;

        const dayInds = dateIndicators[dateStr];
        const dt = new Date(dateStr);
        const weekday = dt.getDay(); // 0=Sun, 5=Fri

        // Step 1: 评分
        const dayScores = {};
        for (const [code, ind] of Object.entries(dayInds)) {
            const def = ETF_DEFS[code];
            let score;
            if (def.type === 'nonA') {
                score = scoreETF_Gold(ind, dateStr);
            } else {
                score = scoreETF_A(ind, def.name, dateStr);
            }
            score = applyV32Corrections(score);
            score = checkGates(score, ind);
            dayScores[code] = score;
        }

        // Step 2: 计算NAV
        let nav = cash;
        for (const [code, h] of Object.entries(holdings)) {
            if (dayInds[code]) {
                nav += h.shares * dayInds[code].close * 100;
            }
        }

        if (nav > peakNav) peakNav = nav;
        const dd = peakNav > 0 ? (peakNav - nav) / peakNav : 0;
        if (dd > maxDrawdown) maxDrawdown = dd;

        navHistory.push({ date: dateStr, nav, cash, drawdown: dd, peak: peakNav });

        // Step 3: 周五调仓
        let trades = [];
        if (weekday === 5) {
            trades = generateWeeklyTrades(holdings, dayScores, cash, nav, dateStr);
        }

        // 闸门D非周五也触发
        for (const [code, score] of Object.entries(dayScores)) {
            if (score.gates && score.gates['D'] && holdings[code]) {
                if (!trades.find(t => t.code === code && t.action === 'SELL')) {
                    const price = score.close;
                    const shares = holdings[code].shares;
                    trades.push({
                        code, name: ETF_DEFS[code].name,
                        action: 'SELL', shares, price,
                        amount: shares * price * 100 * (1 - TRADING_COST_PCT),
                        reason: '闸门D次日响应'
                    });
                }
            }
        }

        // 执行交易
        for (const trade of trades) {
            const code = trade.code;
            if (trade.action === 'BUY') {
                if (trade.amount <= cash) {
                    cash -= trade.amount;
                    if (holdings[code]) {
                        const old = holdings[code];
                        const newShares = old.shares + trade.shares;
                        const newAvgCost = (old.cost * old.shares + trade.price * trade.shares) / newShares;
                        holdings[code] = { shares: newShares, cost: newAvgCost };
                    } else {
                        holdings[code] = { shares: trade.shares, cost: trade.price };
                    }
                    totalTrades++;
                    tradeLog.push({ ...trade, date: dateStr, cashAfter: cash });
                }
            } else if (trade.action === 'SELL') {
                if (holdings[code]) {
                    const sellShares = Math.min(trade.shares, holdings[code].shares);
                    const proceeds = sellShares * trade.price * 100 * (1 - TRADING_COST_PCT);
                    cash += proceeds;
                    holdings[code].shares -= sellShares;
                    if (holdings[code].shares === 0) delete holdings[code];
                    totalTrades++;
                    tradeLog.push({ ...trade, date: dateStr, cashAfter: cash, shares: sellShares });
                }
            }
        }

        // 记录评分
        if (i % 20 === 0 || weekday === 5) {
            for (const [code, score] of Object.entries(dayScores)) {
                dailyScoresLog.push({
                    date: dateStr, code,
                    total: score.finalTotal, pos52w: Math.round(score.pos52w * 10) / 10,
                    gates: Object.keys(score.gates || {}).join(','),
                    corrections: (score.corrections || []).join(',')
                });
            }
        }
    }

    // 计算最终结果
    const lastDate = sortedDates[sortedDates.length - 1];
    let finalNav = cash;
    for (const [code, h] of Object.entries(holdings)) {
        let finalPrice = h.cost;
        if (etfDataAll[code]) {
            const lastRows = etfDataAll[code].filter(r => r.date <= lastDate);
            if (lastRows.length > 0) finalPrice = lastRows[lastRows.length - 1].close;
        }
        finalNav += h.shares * finalPrice * 100;
    }

    const totalReturn = (finalNav / INITIAL_CAPITAL - 1) * 100;
    const startDt = new Date(sortedDates[0]);
    const endDt = new Date(lastDate);
    const years = (endDt - startDt) / (365.25 * 24 * 3600 * 1000);
    const annualReturn = (Math.pow(finalNav / INITIAL_CAPITAL, 1 / years) - 1) * 100;

    // 波动率
    const dailyReturns = [];
    for (let i = 1; i < navHistory.length; i++) {
        dailyReturns.push(navHistory[i].nav / navHistory[i-1].nav - 1);
    }
    let annualVol = 0, sharpe = 0;
    if (dailyReturns.length > 0) {
        const avgRet = dailyReturns.reduce((a, b) => a + b, 0) / dailyReturns.length;
        const variance = dailyReturns.reduce((s, r) => s + (r - avgRet) ** 2, 0) / dailyReturns.length;
        const dailyVol = Math.sqrt(variance);
        annualVol = dailyVol * Math.sqrt(252);
        sharpe = annualVol > 0 ? ((annualReturn / 100) - 0.025) / (annualVol / 100) : 0;
    }

    return {
        finalNav, totalReturn, annualReturn, annualVol: annualVol * 100, maxDrawdown: maxDrawdown * 100,
        sharpe, totalTrades, navHistory, tradeLog, holdingsEnd: holdings, cashEnd: cash,
        dailyScoresLog, startDate: sortedDates[0], endDate: lastDate
    };
}

// ============================================================
// 8. 基准计算
// ============================================================
function calcBenchmark(etfDataAll) {
    const allDates = new Set();
    for (const data of Object.values(etfDataAll)) {
        for (const row of data) allDates.add(row.date);
    }
    const sortedDates = [...allDates].sort();
    const startPrices = {};
    const benchNav = [];

    for (const dateStr of sortedDates) {
        const dailyVals = [];
        for (const [code, data] of Object.entries(etfDataAll)) {
            const avail = ETF_DEFS[code].availableFrom;
            if (dateStr < avail) continue;
            const row = data.find(r => r.date === dateStr);
            if (row) {
                if (!startPrices[code]) {
                    const first = data.find(r => r.date >= '2021-01-01');
                    if (first) startPrices[code] = first.close;
                }
                if (startPrices[code] && startPrices[code] > 0) {
                    dailyVals.push(row.close / startPrices[code]);
                }
            }
        }
        if (dailyVals.length > 0) {
            const avgRet = dailyVals.reduce((a, b) => a + b, 0) / dailyVals.length;
            benchNav.push({ date: dateStr, nav: INITIAL_CAPITAL * avgRet });
        }
    }
    return benchNav;
}

// ============================================================
// 主程序
// ============================================================
console.log("=".repeat(60));
console.log("Promise v3.2 2021年日线模拟");
console.log("=".repeat(60));

console.log("\n[1/7] 加载数据...");
const etfDataAll = loadAll();

if (Object.keys(etfDataAll).length === 0) {
    console.log("错误: 无数据!");
    process.exit(1);
}

console.log(`\n[2/7] 运行模拟 (初始资金 ¥${INITIAL_CAPITAL.toLocaleString()})...`);
const result = runSimulation(etfDataAll);

console.log(`\n[3/7] 计算基准...`);
const benchNav = calcBenchmark(etfDataAll);
let benchReturn = 0;
if (benchNav.length > 0) {
    benchReturn = (benchNav[benchNav.length - 1].nav / benchNav[0].nav - 1) * 100;
}

// ============================================================
// 输出报告
// ============================================================
const lines = [];
lines.push("# Promise v3.2 体系 · 2021年日线模拟交易报告\n");
lines.push(`> 生成日期: 2026-05-21 | 模拟引擎: Node.js v3.2\n`);
lines.push(`> 初始资金: ¥${INITIAL_CAPITAL.toLocaleString()} | 模拟周期: ${result.startDate} ~ ${result.endDate}\n`);
lines.push("\n---\n\n");

// 年度绩效
lines.push("## 一、2021年绩效总表\n\n");
lines.push("| 指标 | 数值 |\n");
lines.push("|------|------|\n");
lines.push(`| 年末净值 | ¥${result.finalNav.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} |\n`);
lines.push(`| 年化收益率 | ${result.annualReturn >= 0 ? '+' : ''}${result.annualReturn.toFixed(2)}% |\n`);
lines.push(`| 累计收益率 | ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(2)}% |\n`);
lines.push(`| 最大回撤 | -${result.maxDrawdown.toFixed(2)}% |\n`);
lines.push(`| 年化波动率 | ${result.annualVol.toFixed(2)}% |\n`);
lines.push(`| 夏普比率 | ${result.sharpe.toFixed(2)} |\n`);
lines.push(`| 总交易次数 | ${result.totalTrades} |\n`);
lines.push(`| 基准收益(等权) | ${benchReturn >= 0 ? '+' : ''}${benchReturn.toFixed(2)}% |\n`);
lines.push(`| **超额收益** | **${(result.totalReturn - benchReturn) >= 0 ? '+' : ''}${(result.totalReturn - benchReturn).toFixed(2)}%** |\n`);
lines.push("\n---\n\n");

// 净值曲线
lines.push("## 二、净值变化(月度快照)\n\n");
lines.push("| 日期 | 净值 | 现金 | 持仓 | 回撤 |\n");
lines.push("|------|------|------|------|------|\n");
const shownMonths = new Set();
for (const entry of result.navHistory) {
    const month = entry.date.substring(0, 7);
    if (!shownMonths.has(month)) {
        shownMonths.add(month);
        const holdingsVal = entry.nav - entry.cash;
        lines.push(`| ${entry.date} | ¥${entry.nav.toFixed(0)} | ¥${entry.cash.toFixed(0)} | ¥${holdingsVal.toFixed(0)} | -${(entry.drawdown * 100).toFixed(1)}% |\n`);
    }
}
const lastEntry = result.navHistory[result.navHistory.length - 1];
if (!shownMonths.has(lastEntry.date.substring(0, 7))) {
    const holdingsVal = lastEntry.nav - lastEntry.cash;
    lines.push(`| ${lastEntry.date} | ¥${lastEntry.nav.toFixed(0)} | ¥${lastEntry.cash.toFixed(0)} | ¥${holdingsVal.toFixed(0)} | -${(lastEntry.drawdown * 100).toFixed(1)}% |\n`);
}
lines.push("\n---\n\n");

// 交易记录
lines.push("## 三、交易明细\n\n");
lines.push("| 日期 | 标的 | 方向 | 手数 | 成交价 | 金额 | 原因 |\n");
lines.push("|------|------|------|------|--------|------|------|\n");
for (const t of result.tradeLog) {
    const action = t.action === 'BUY' ? '买入' : '卖出';
    lines.push(`| ${t.date} | ${t.name}(${t.code}) | ${action} | ${t.shares}手 | ¥${t.price.toFixed(3)} | ¥${t.amount.toFixed(0)} | ${t.reason || ''} |\n`);
}
if (result.tradeLog.length === 0) {
    lines.push("| — | — | — | — | — | — | (无交易) |\n");
}
lines.push("\n---\n\n");

// 年末持仓
lines.push("## 四、年末持仓\n\n");
lines.push("| 标的 | 代码 | 手数 | 成本价 | 市值 |\n");
lines.push("|------|------|------|--------|------|\n");
for (const [code, h] of Object.entries(result.holdingsEnd)) {
    const name = ETF_DEFS[code].name;
    let finalPrice = h.cost;
    if (etfDataAll[code]) {
        const lastRows = etfDataAll[code].filter(r => r.date <= result.endDate);
        if (lastRows.length > 0) finalPrice = lastRows[lastRows.length - 1].close;
    }
    const marketVal = h.shares * finalPrice * 100;
    lines.push(`| ${name} | ${code} | ${h.shares}手 | ¥${h.cost.toFixed(3)} | ¥${marketVal.toFixed(0)} |\n`);
}
lines.push(`| 现金 | — | — | — | ¥${result.cashEnd.toFixed(0)} |\n`);
lines.push(`| **合计** | | | | **¥${result.finalNav.toFixed(0)}** |\n`);
lines.push("\n---\n\n");

// 关键节点评分
lines.push("## 五、关键节点评分快照(月度)\n\n");
lines.push("| 日期 | ETF | 总分 | 52w位置 | 闸门 | 修正 |\n");
lines.push("|------|-----|------|---------|------|------|\n");
const shown = new Set();
for (const entry of result.dailyScoresLog) {
    const key = entry.date.substring(0, 7) + '_' + entry.code;
    if (!shown.has(key)) {
        shown.add(key);
        const name = ETF_DEFS[entry.code] ? ETF_DEFS[entry.code].name : entry.code;
        lines.push(`| ${entry.date} | ${name} | ${entry.total.toFixed(1)} | ${entry.pos52w.toFixed(1)}% | ${entry.gates} | ${entry.corrections.substring(0, 40)} |\n`);
    }
}
lines.push("\n---\n\n");

// 总结
lines.push("## 六、模拟总结\n\n");
lines.push(`- **2021年模拟收益率**: ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(2)}%\n`);
lines.push(`- **vs基准**: ${(result.totalReturn - benchReturn) >= 0 ? '+' : ''}${(result.totalReturn - benchReturn).toFixed(2)}%超额\n`);
lines.push(`- **最大回撤**: -${result.maxDrawdown.toFixed(2)}%\n`);
lines.push(`- **交易次数**: ${result.totalTrades}笔\n`);
lines.push(`- **最终净值**: ¥${result.finalNav.toFixed(0)}\n`);
lines.push(`- **年化波动率**: ${result.annualVol.toFixed(2)}%\n`);
lines.push(`- **夏普比率**: ${result.sharpe.toFixed(2)}\n`);

// 与已有月度模拟对比
lines.push("\n### 与月度模拟(模拟2020-2021.md)对比\n\n");
lines.push("| 指标 | 本次日线模拟 | 月度模拟 | 差异 |\n");
lines.push("|------|------------|---------|------|\n");
lines.push(`| 年末收益率 | ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(1)}% | +3.0% | ${(result.totalReturn - 3.0) >= 0 ? '+' : ''}${(result.totalReturn - 3.0).toFixed(1)}% |\n`);
lines.push(`| 最大回撤 | -${result.maxDrawdown.toFixed(1)}% | -3.8% | — |\n`);
lines.push(`| 交易次数 | ${result.totalTrades} | 7 | — |\n`);

lines.push("\n---\n\n");
lines.push("*Promise机构 · v3.2日线模拟 · 2026-05-21 · Node.js自动生成*\n");

// 写入文件
const outputPath = "C:/Users/Administrator/Desktop/A股投资/投委会决策/2026-05-21/日线模拟_2021.md";
fs.writeFileSync(outputPath, lines.join(''), 'utf8');

console.log("\n" + "=".repeat(60));
console.log("模拟完成!");
console.log(`报告已写入: ${outputPath}`);
console.log(`年末净值: ¥${result.finalNav.toFixed(0)}`);
console.log(`累计收益率: ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(2)}%`);
console.log(`最大回撤: -${result.maxDrawdown.toFixed(2)}%`);
console.log(`交易次数: ${result.totalTrades}`);
console.log(`基准收益: ${benchReturn >= 0 ? '+' : ''}${benchReturn.toFixed(2)}%`);
console.log(`超额收益: ${(result.totalReturn - benchReturn) >= 0 ? '+' : ''}${(result.totalReturn - benchReturn).toFixed(2)}%`);
console.log("=".repeat(60));
