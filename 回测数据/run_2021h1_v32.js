#!/usr/bin/env node
/**
 * Promise v3.2 体系 · 2021年1-6月 日线模拟
 * 5只ETF: 创业板(159915), 军工(512660), 黄金(518880), 新能源车(515030), 创新药(159992)
 * 周五调仓, 初始¥20,000
 */
const fs = require('fs');
const path = require('path');

// ============================================================
// 配置
// ============================================================
const INITIAL_CAPITAL = 20000.0;
const SINGLE_ETF_CAP = 0.30;
const TRADING_COST = 0.0005;

const ETF_DEFS = {
    "159915": {name: "创业板",   type: "A",    available_from: "2021-01-01"},
    "512660": {name: "军工",     type: "A",    available_from: "2021-01-01"},
    "518880": {name: "黄金",     type: "nonA", available_from: "2021-01-01"},
    "515030": {name: "新能源车", type: "A",    available_from: "2021-03-01"},
    "159992": {name: "创新药",   type: "A",    available_from: "2021-04-01"},
};

const END_DATE = "2021-06-30";
const DATA_DIR = "C:\\Users\\Administrator\\.claude\\projects\\C--Users-Administrator-Desktop-A---\\244638ac-6344-4784-bfd4-1f08dc382548\\tool-results";
const FILE_MAP = {
    "159915": "mcp-stock-sdk-get_history_kline-1779353706740.txt",
    "512660": "mcp-stock-sdk-get_history_kline-1779353744173.txt",
    "518880": "mcp-stock-sdk-get_history_kline-1779353743936.txt",
    "515030": "mcp-stock-sdk-get_history_kline-1779353743924.txt",
    "159992": "mcp-stock-sdk-get_history_kline-1779353706895.txt",
};
const OUTPUT_PATH = "C:\\Users\\Administrator\\Desktop\\A股投资\\投委会决策\\2026-05-21\\日线模拟_2021H1.md";

// ============================================================
// 1. 数据加载
// ============================================================
function loadEtfData(code) {
    const filepath = path.join(DATA_DIR, FILE_MAP[code]);
    const raw = JSON.parse(fs.readFileSync(filepath, 'utf-8'));
    raw.sort((a, b) => a.date.localeCompare(b.date));
    return raw.filter(r => r.date >= "2021-01-01" && r.date <= END_DATE);
}

function loadAll() {
    const etfData = {};
    for (const code of Object.keys(FILE_MAP)) {
        console.log(`  加载 ${code} ${ETF_DEFS[code].name}...`);
        const data = loadEtfData(code);
        if (data.length > 0) {
            etfData[code] = data;
            console.log(`    -> ${data.length} 条, ${data[0].date} ~ ${data[data.length-1].date}`);
        }
    }
    return etfData;
}

// ============================================================
// 2. 指标计算
// ============================================================
function calcMA(values, n) {
    if (values.length < n) return null;
    return values.slice(-n).reduce((a, b) => a + b, 0) / n;
}

function computeIndicators(data) {
    const closes = [], highs = [], lows = [], volumes = [];
    return data.map(row => {
        closes.push(row.close);
        highs.push(row.high);
        lows.push(row.low);
        volumes.push(row.volume);

        const ma5 = calcMA(closes, 5);
        const ma20 = calcMA(closes, 20);
        const ma60 = calcMA(closes, 60);

        const lb = Math.min(252, closes.length);
        const h52 = Math.max(...highs.slice(-lb));
        const l52 = Math.min(...lows.slice(-lb));
        const pos52w = h52 !== l52 ? (closes[closes.length-1] - l52) / (h52 - l52) * 100 : 50;

        const vol4w = volumes.slice(-20).reduce((a,b)=>a+b,0) / Math.min(20, volumes.slice(-20).length);
        const vol12w = volumes.length >= 60 ? volumes.slice(-60).reduce((a,b)=>a+b,0) / 60 : vol4w;
        const volRatio = vol12w > 0 ? vol4w / vol12w : 1.0;

        return {
            ...row,
            ma5, ma20, ma60,
            pos52w, volRatio,
            high52w: h52, low52w: l52,
        };
    });
}

// ============================================================
// 3. v3.2 七维评分
// ============================================================
function scoreTrend(ind) {
    const {ma5, ma20, ma60, close} = ind;
    if (ma5 === null || ma20 === null) return 12;
    if (ma60 && close > ma5 && ma5 > ma20 && ma20 > ma60) return 23;
    if (ma5 > ma20) return 20;
    if (ma5 > ma20 && ma60 && ma5 > ma60) return 18;
    if (Math.abs(ma5 - ma20) / ma20 < 0.02) return 14;
    if (ma5 < ma20 && (!ma60 || ma5 > ma60)) return 10;
    if (ma60 && ma5 < ma20 && ma20 < ma60) return 5;
    if (ma60 && close < ma5 && ma5 < ma20 && ma20 < ma60) return 3;
    return 10;
}

function scoreFundFlow(ind) {
    const vr = ind.volRatio;
    if (vr > 1.5) return 23;
    if (vr > 1.3) return 20;
    if (vr > 1.1) return 17;
    if (vr > 0.9) return 14;
    if (vr > 0.7) return 11;
    if (vr > 0.5) return 7;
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
        if (m <= 5) return 12;
        return 10;
    } else if (etfName === "军工") {
        return 13;
    } else if (etfName === "黄金") {
        if (m <= 3) return 9;
        return 10;
    } else if (etfName === "新能源车") {
        return 14;
    } else if (etfName === "创新药") {
        if (m <= 5) return 10;
        return 9;
    }
    return 10;
}

function scoreRotation(ind) {
    if (ind.pos52w > 70) return 7;
    if (ind.pos52w < 30) return 8;
    return 5;
}

function scoreSentiment(dateStr) {
    const m = parseInt(dateStr.substring(5, 7));
    if (m === 1) return 4;
    if (m === 2) return 2;
    if (m === 3) return 1;
    if (m <= 5) return 3;
    return 3;
}

function scoreExternalRisk(dateStr) {
    const m = parseInt(dateStr.substring(5, 7));
    if (m <= 2) return 3;
    if (m <= 3) return 2;
    return 4;
}

function scoreEtfA(ind, etfName, dateStr) {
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
        pos52w: ind.pos52w, volRatio: ind.volRatio,
        ma5: ind.ma5, ma20: ind.ma20, ma60: ind.ma60,
        close: ind.close, low52w: ind.low52w,
    };
}

function scoreEtfGold(ind, dateStr) {
    const trend = scoreTrend(ind) * 30 / 25;
    const fund = scoreFundFlow(ind) * 25 / 25;
    const val = scoreValuation(ind) * 25 / 15;
    const sentiment = scoreSentiment(dateStr) * 10 / 5;
    const external = scoreExternalRisk(dateStr) * 10 / 5;
    const total = trend + fund + val + sentiment + external;
    return {
        trend: Math.round(trend * 10) / 10, fund: Math.round(fund * 10) / 10,
        valuation: Math.round(val * 10) / 10, policy: 0, rotation: 0,
        sentiment: Math.round(sentiment * 10) / 10, external: Math.round(external * 10) / 10,
        total: Math.round(total * 10) / 10, pos52w: ind.pos52w, volRatio: ind.volRatio,
        ma5: ind.ma5, ma20: ind.ma20, ma60: ind.ma60,
        close: ind.close, low52w: ind.low52w,
    };
}

// ============================================================
// 4. v3.2 修正 + 闸门
// ============================================================
function applyCorrections(sc) {
    let total = sc.total;
    const pos = sc.pos52w;
    const val = sc.valuation;
    const fund = sc.fund;
    const policy = sc.policy || 0;
    const sentiment = sc.sentiment;
    const external = sc.external;
    const vr = sc.volRatio || 1.0;
    let corrections = [];
    let bonus = 0;

    // 修正1: 估值0限制器
    if (pos > 90 && total > 60) {
        const excess = total - 60;
        bonus -= excess;
        corrections.push(`估值0限制:${Math.round(total)}→60`);
    }
    // 修正2: 双底超配
    if (val >= 12 && fund >= 18 && (total + bonus) < 60) {
        bonus += 15;
        corrections.push("双底超配+15");
    }
    // 修正4: 情绪反转
    if (sentiment <= 1 && val >= 12) {
        bonus += 3;
        corrections.push("情绪反转+3");
    }
    // 修正5: 外部冲击修正
    if (external <= 2 && policy >= 10) {
        bonus += 10;
        corrections.push("外部冲击修正+10");
    }
    // 修正8: 底部卖压衰竭
    if (pos < 20 && vr < 0.85) {
        bonus += 8;
        corrections.push("卖压衰竭+8");
    }

    const final = Math.max(5, Math.min(100, total + bonus));
    sc.corrections = corrections;
    sc.final_total = Math.round(final * 10) / 10;
    return sc;
}

function checkGates(sc) {
    const pos = sc.pos52w;
    const external = sc.external;
    const close = sc.close;
    const low52 = sc.low52w || 0;
    const ma5 = sc.ma5;
    const ma20 = sc.ma20;
    const policy = sc.policy || 0;
    const gates = {};
    let cap = 1.0;
    let minPos = 0.0;

    // A: 外部风险
    if (external <= 1) { cap = Math.min(cap, 0.30); gates['A'] = '上限30%'; }
    else if (external <= 2) { cap = Math.min(cap, 0.50); gates['A'] = '上限50%'; }

    // B: 52w<10%
    if (pos < 10) { minPos = Math.max(minPos, 0.30); gates['B'] = '下限30%'; }

    // C: pos>95+MA死叉+政策弱
    if (pos > 95 && ma5 && ma20 && ma5 < ma20 && policy < 6) {
        cap = Math.min(cap, 0.40);
        gates['C'] = '上限40%';
    }

    // D: 跌破52w低点
    if (low52 > 0 && close < low52 * 0.99) {
        cap = 0.0;
        gates['D'] = '空仓!';
    }

    // E: pos>85
    if (pos > 85) {
        cap = Math.min(cap, 0.40);
        gates['E'] = '上限40%';
    }

    sc.gates = gates;
    sc.gate_cap = cap;
    sc.gate_min_pos = minPos;
    return sc;
}

// ============================================================
// 5. 调仓决策
// ============================================================
function decideTarget(sc, totalNav) {
    const fs = sc.final_total;
    const cap = sc.gate_cap;
    const minPos = sc.gate_min_pos;

    let tp;
    if (fs >= 75) tp = 0.80;
    else if (fs >= 60) tp = 0.65;
    else if (fs >= 45) tp = 0.50;
    else if (fs >= 30) tp = 0.30;
    else tp = 0.10;

    tp = Math.min(tp, cap, SINGLE_ETF_CAP);
    tp = Math.max(tp, minPos);
    return {amount: totalNav * tp, pct: tp};
}

function generateTrades(holdings, allScores, cash, totalNav, dateStr) {
    const trades = [];

    // 强制清仓(闸门D)
    for (const [code, sc] of Object.entries(allScores)) {
        if (sc.gates['D'] && holdings[code]) {
            trades.push({
                code, name: ETF_DEFS[code].name,
                action: 'SELL', shares: holdings[code].shares,
                price: sc.close, reason: '闸门D强制清仓'
            });
        }
    }

    // 目标仓位
    const targets = {};
    for (const [code, sc] of Object.entries(allScores)) {
        targets[code] = {...decideTarget(sc, totalNav), score: sc.final_total};
    }

    // 排序
    const sorted = Object.entries(targets).sort((a, b) => b[1].score - a[1].score);

    // 总仓位上限85%
    const totalT = sorted.reduce((s, [, t]) => s + t.amount, 0);
    if (totalT > totalNav * 0.85) {
        const scale = (totalNav * 0.85) / totalT;
        for (const [, t] of sorted) t.amount *= scale;
    }

    // 生成买卖
    for (const [code, t] of Object.entries(targets)) {
        if (!allScores[code]) continue;
        const sc = allScores[code];
        const price = sc.close;
        const targetShares = Math.max(0, Math.floor(t.amount / (price * 100)));
        const currentShares = code in holdings ? holdings[code].shares : 0;
        const diff = targetShares - currentShares;

        if (diff > 0 && sc.final_total >= 50) {
            trades.push({
                code, name: ETF_DEFS[code].name,
                action: 'BUY', shares: diff, price,
                reason: `评分${sc.final_total.toFixed(0)} ${(sc.corrections||[]).join(' ')}`
            });
        } else if (diff < -1) {
            trades.push({
                code, name: ETF_DEFS[code].name,
                action: 'SELL', shares: -diff, price,
                reason: `评分${sc.final_total.toFixed(0)}减仓`
            });
        }
    }
    return trades;
}

// ============================================================
// 6. 主模拟循环
// ============================================================
function runSimulation(etfDataAll) {
    // 收集日期
    const allDatesSet = new Set();
    for (const data of Object.values(etfDataAll)) {
        for (const row of data) allDatesSet.add(row.date);
    }
    const allDates = Array.from(allDatesSet).sort();

    // 计算指标
    console.log("\n计算技术指标...");
    const etfIndicators = {};
    for (const [code, data] of Object.entries(etfDataAll)) {
        etfIndicators[code] = computeIndicators(data);
        console.log(`  ${code} ${ETF_DEFS[code].name}: ${etfIndicators[code].length}条`);
    }

    // 日期->指标索引
    const dateIndicators = {};
    for (const [code, inds] of Object.entries(etfIndicators)) {
        const avail = ETF_DEFS[code].available_from;
        for (const ind of inds) {
            if (ind.date >= avail) {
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
    let peakNav = INITIAL_CAPITAL;
    let maxDd = 0;

    const totalDays = allDates.length;
    console.log(`\n模拟 ${allDates[0]} ~ ${allDates[allDates.length-1]}, ${totalDays}个交易日...`);

    for (let i = 0; i < allDates.length; i++) {
        const dateStr = allDates[i];
        if (!dateIndicators[dateStr]) continue;

        const dayIndicators = dateIndicators[dateStr];
        const dt = new Date(dateStr);
        const isFriday = (dt.getDay() === 5);

        // 评分
        const dayScores = {};
        for (const [code, ind] of Object.entries(dayIndicators)) {
            const ed = ETF_DEFS[code];
            let sc;
            if (ed.type === 'nonA') {
                sc = scoreEtfGold(ind, dateStr);
            } else {
                sc = scoreEtfA(ind, ed.name, dateStr);
            }
            sc = applyCorrections(sc);
            sc = checkGates(sc);
            dayScores[code] = sc;
        }

        // 计算NAV
        let nav = cash;
        for (const [code, h] of Object.entries(holdings)) {
            if (dayIndicators[code]) {
                nav += h.shares * dayIndicators[code].close * 100;
            }
        }

        if (nav > peakNav) peakNav = nav;
        const dd = peakNav > 0 ? (peakNav - nav) / peakNav : 0;
        maxDd = Math.max(maxDd, dd);
        navHistory.push({date: dateStr, nav, cash, dd});

        // 交易决策
        let trades = [];
        if (isFriday) {
            trades = generateTrades(holdings, dayScores, cash, nav, dateStr);
        } else {
            // 闸门D即时响应
            for (const [code, sc] of Object.entries(dayScores)) {
                if (sc.gates['D'] && code in holdings) {
                    if (!trades.some(t => t.code === code)) {
                        trades.push({
                            code, name: ETF_DEFS[code].name,
                            action: 'SELL', shares: holdings[code].shares,
                            price: sc.close, reason: '闸门D即时清仓'
                        });
                    }
                }
            }
        }

        // 执行交易
        for (const trade of trades) {
            const code = trade.code;
            if (trade.action === 'BUY') {
                const cost = trade.shares * trade.price * 100 * (1 + TRADING_COST);
                if (cost <= cash) {
                    cash -= cost;
                    if (code in holdings) {
                        const oldS = holdings[code].shares;
                        const oldC = holdings[code].cost;
                        const ns = oldS + trade.shares;
                        holdings[code] = {
                            shares: ns,
                            cost: (oldC * oldS + trade.price * trade.shares) / ns
                        };
                    } else {
                        holdings[code] = {shares: trade.shares, cost: trade.price};
                    }
                    tradeLog.push({...trade, date: dateStr, amount: cost});
                }
            } else if (trade.action === 'SELL') {
                if (code in holdings) {
                    const ss = Math.min(trade.shares, holdings[code].shares);
                    const proceeds = ss * trade.price * 100 * (1 - TRADING_COST);
                    cash += proceeds;
                    holdings[code].shares -= ss;
                    if (holdings[code].shares <= 0) delete holdings[code];
                    tradeLog.push({...trade, date: dateStr, amount: proceeds, shares: ss});
                }
            }
        }
    }

    // 最终NAV
    let finalNav = cash;
    const lastDate = allDates[allDates.length - 1];
    for (const [code, h] of Object.entries(holdings)) {
        if (dateIndicators[lastDate] && dateIndicators[lastDate][code]) {
            finalNav += h.shares * dateIndicators[lastDate][code].close * 100;
        } else {
            finalNav += h.shares * h.cost * 100;
        }
    }

    const totalReturn = (finalNav / INITIAL_CAPITAL - 1) * 100;
    const dailyReturns = [];
    for (let i = 1; i < navHistory.length; i++) {
        dailyReturns.push(navHistory[i].nav / navHistory[i-1].nav - 1);
    }
    const avgRet = dailyReturns.length > 0 ? dailyReturns.reduce((a,b)=>a+b,0) / dailyReturns.length : 0;
    const variance = dailyReturns.length > 0 ? dailyReturns.reduce((s,r)=>s+(r-avgRet)**2,0) / dailyReturns.length : 0;
    const dailyVol = Math.sqrt(variance);
    const annualVol = dailyVol * Math.sqrt(252);

    return {
        finalNav, totalReturn, maxDrawdown: maxDd * 100,
        annualVol: annualVol * 100,
        tradeLog, navHistory, holdingsEnd: holdings, cashEnd: cash,
        startDate: allDates[0], endDate: allDates[allDates.length - 1],
    };
}

// ============================================================
// 7. 基准计算
// ============================================================
function calcBenchmark(etfDataAll) {
    const allDatesSet = new Set();
    for (const data of Object.values(etfDataAll)) {
        for (const row of data) allDatesSet.add(row.date);
    }
    const allDates = Array.from(allDatesSet).sort();

    const startPrices = {};
    const benchNav = [];
    for (const dateStr of allDates) {
        const dailyVals = [];
        for (const [code, data] of Object.entries(etfDataAll)) {
            const avail = ETF_DEFS[code].available_from;
            if (dateStr < avail) continue;
            for (const row of data) {
                if (row.date === dateStr) {
                    if (!(code in startPrices)) {
                        for (const r of data) {
                            if (r.date >= avail) { startPrices[code] = r.close; break; }
                        }
                    }
                    if (code in startPrices && startPrices[code] > 0) {
                        dailyVals.push(row.close / startPrices[code]);
                    }
                    break;
                }
            }
        }
        if (dailyVals.length > 0) {
            benchNav.push({date: dateStr, nav: INITIAL_CAPITAL * dailyVals.reduce((a,b)=>a+b,0) / dailyVals.length});
        }
    }
    return benchNav;
}

// ============================================================
// 8. 报告输出
// ============================================================
function writeReport(result, benchNav, etfDataAll) {
    let benchReturn = 0;
    if (benchNav.length > 1) {
        benchReturn = (benchNav[benchNav.length-1].nav / benchNav[0].nav - 1) * 100;
    }

    const lines = [];
    const L = s => lines.push(s);

    L("# Promise v3.2 体系 · 2021年1-6月 日线模拟交易报告\n");
    L(`> 生成日期: 2026-05-21 | 模拟引擎: Node.js v3.2 日线级\n`);
    L(`> 初始资金: ${INITIAL_CAPITAL.toLocaleString('zh-CN')}元 | 模拟周期: ${result.startDate} ~ ${result.endDate}\n`);
    L(`> ETF池: 创业板(159915)、军工(512660)、黄金(518880)、新能源车(515030)、创新药(159992)\n`);
    L(`> 调仓频率: 每周五收盘 | 修正规则: v3.2七项修正 | 闸门: A/B/C/D/E五道\n`);
    L("\n---\n\n");

    // 一、绩效总表
    L("## 一、半年绩效总表\n\n");
    L("| 指标 | 数值 |\n");
    L("|------|------|\n");
    L(`| 期初净值 | ${INITIAL_CAPITAL.toLocaleString('zh-CN')}元 |\n`);
    L(`| **半年末净值** | **${Math.round(result.finalNav).toLocaleString('zh-CN')}元** |\n`);
    L(`| 累计收益率 | **${result.totalReturn.toFixed(1)}%** |\n`);
    L(`| **最大回撤** | **-${result.maxDrawdown.toFixed(1)}%** |\n`);
    L(`| 年化波动率 | ${result.annualVol.toFixed(1)}% |\n`);
    L(`| 总交易次数 | ${result.tradeLog.length}笔 |\n`);
    L(`| 期末持仓ETF数 | ${Object.keys(result.holdingsEnd).length}只 |\n`);
    L(`| 期末现金 | ${Math.round(result.cashEnd).toLocaleString('zh-CN')}元 |\n`);
    L(`| 等权基准收益 | ${benchReturn.toFixed(1)}% |\n`);
    L(`| **超额收益** | **${(result.totalReturn - benchReturn).toFixed(1)}%** |\n`);
    L("\n---\n\n");

    // 二、净值变化
    L("## 二、净值变化（月度快照）\n\n");
    L("| 日期 | 净值 | 现金 | 持仓市值 | 回撤 |\n");
    L("|------|------|------|----------|------|\n");
    const shown = new Set();
    for (const e of result.navHistory) {
        const m = e.date.substring(0, 7);
        if (!shown.has(m)) {
            shown.add(m);
            const hv = e.nav - e.cash;
            L(`| ${e.date} | ${Math.round(e.nav).toLocaleString('zh-CN')} | ${Math.round(e.cash).toLocaleString('zh-CN')} | ${Math.round(hv).toLocaleString('zh-CN')} | -${(e.dd*100).toFixed(1)}% |\n`);
        }
    }
    const last = result.navHistory[result.navHistory.length - 1];
    if (!shown.has(last.date.substring(0, 7))) {
        const hv = last.nav - last.cash;
        L(`| ${last.date} | ${Math.round(last.nav).toLocaleString('zh-CN')} | ${Math.round(last.cash).toLocaleString('zh-CN')} | ${Math.round(hv).toLocaleString('zh-CN')} | -${(last.dd*100).toFixed(1)}% |\n`);
    }
    L("\n---\n\n");

    // 三、交易记录
    L("## 三、交易记录\n\n");
    L("| 日期 | 标的 | 方向 | 手数 | 成交价 | 金额 | 原因 |\n");
    L("|------|------|------|------|--------|------|------|\n");
    for (const t of result.tradeLog) {
        const action = t.action === 'BUY' ? '买入' : '卖出';
        L(`| ${t.date} | ${t.name}(${t.code}) | ${action} | ${t.shares} | ${t.price.toFixed(3)} | ${Math.round(t.amount).toLocaleString('zh-CN')} | ${t.reason || ''} |\n`);
    }
    if (result.tradeLog.length === 0) {
        L("| — | — | — | — | — | — | (无交易) |\n");
    }
    L("\n---\n\n");

    // 四、期末持仓
    L("## 四、半年末持仓\n\n");
    L("| 标的 | 代码 | 手数 | 成本价 | 现价 | 市值 | 盈亏 |\n");
    L("|------|------|------|--------|------|------|------|\n");
    const lastDate = result.endDate;
    for (const [code, h] of Object.entries(result.holdingsEnd)) {
        const name = ETF_DEFS[code].name;
        let finalPrice = h.cost;
        if (etfDataAll[code]) {
            for (const row of etfDataAll[code]) {
                if (row.date <= lastDate) finalPrice = row.close;
            }
        }
        const mv = h.shares * finalPrice * 100;
        const pnl = ((finalPrice - h.cost) / h.cost * 100);
        L(`| ${name} | ${code} | ${h.shares} | ${h.cost.toFixed(3)} | ${finalPrice.toFixed(3)} | ${Math.round(mv).toLocaleString('zh-CN')} | ${pnl >= 0 ? '+' : ''}${pnl.toFixed(1)}% |\n`);
    }
    L(`| 现金 | — | — | — | — | ${Math.round(result.cashEnd).toLocaleString('zh-CN')} | — |\n`);
    L(`| **合计** | | | | | **${Math.round(result.finalNav).toLocaleString('zh-CN')}** | |\n`);
    L("\n---\n\n");

    // 五、各ETF半年表现
    L("## 五、各ETF半年实际涨跌幅\n\n");
    L("| ETF | 代码 | 首日价(入池) | 半年末价 | 半年涨跌 | 期间最高 | 期间最低 | 振幅 |\n");
    L("|-----|------|-------------|----------|----------|----------|----------|------|\n");
    for (const [code, data] of Object.entries(etfDataAll)) {
        const name = ETF_DEFS[code].name;
        const avail = ETF_DEFS[code].available_from;
        let first = null, lastP = null, highP = 0, lowP = 999999;
        for (const row of data) {
            if (row.date >= avail) {
                if (first === null) first = row.close;
                lastP = row.close;
                if (row.close > highP) highP = row.close;
                if (row.close < lowP) lowP = row.close;
            }
        }
        if (first !== null && lastP !== null) {
            const chg = (lastP / first - 1) * 100;
            const amp = (highP / lowP - 1) * 100;
            L(`| ${name} | ${code} | ${first.toFixed(3)} | ${lastP.toFixed(3)} | ${chg >= 0 ? '+' : ''}${chg.toFixed(1)}% | ${highP.toFixed(3)} | ${lowP.toFixed(3)} | ${amp.toFixed(1)}% |\n`);
        }
    }
    L("\n---\n\n");

    // 六、总结
    L("## 六、模拟总结\n\n");
    L(`- **半年收益率**: ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(1)}%\n`);
    L(`- **vs 等权基准**: ${(result.totalReturn - benchReturn) >= 0 ? '+' : ''}${(result.totalReturn - benchReturn).toFixed(1)}%超额\n`);
    L(`- **最大回撤**: -${result.maxDrawdown.toFixed(1)}%\n`);
    L(`- **交易次数**: ${result.tradeLog.length}笔\n`);
    L(`- **半年末净值**: ${Math.round(result.finalNav).toLocaleString('zh-CN')}元\n`);
    L(`- **期末仓位**: ${((result.finalNav - result.cashEnd) / result.finalNav * 100).toFixed(1)}%\n`);
    L("\n---\n\n");
    L("*Promise机构 · v3.2日线模拟 · 2026-05-21 · 自动生成*\n");

    fs.writeFileSync(OUTPUT_PATH, lines.join(''), 'utf-8');

    console.log(`\n报告已写入: ${OUTPUT_PATH}`);
    console.log(`\n${'='.repeat(50)}`);
    console.log(`半年末净值: ${Math.round(result.finalNav).toLocaleString('zh-CN')}元`);
    console.log(`累计收益率: ${result.totalReturn >= 0 ? '+' : ''}${result.totalReturn.toFixed(1)}%`);
    console.log(`最大回撤: -${result.maxDrawdown.toFixed(1)}%`);
    console.log(`交易次数: ${result.tradeLog.length}笔`);
    console.log(`基准收益: ${benchReturn >= 0 ? '+' : ''}${benchReturn.toFixed(1)}%`);
    console.log(`超额收益: ${(result.totalReturn - benchReturn) >= 0 ? '+' : ''}${(result.totalReturn - benchReturn).toFixed(1)}%`);
    console.log(`${'='.repeat(50)}`);
}

// ============================================================
// 主程序
// ============================================================
console.log("=".repeat(50));
console.log("Promise v3.2 · 2021年1-6月 日线模拟");
console.log("=".repeat(50));

console.log("\n[1] 加载数据...");
const etfDataAll = loadAll();

console.log("\n[2] 运行模拟...");
const result = runSimulation(etfDataAll);

console.log("\n[3] 计算基准...");
const benchNav = calcBenchmark(etfDataAll);

console.log("\n[4] 生成报告...");
writeReport(result, benchNav, etfDataAll);
