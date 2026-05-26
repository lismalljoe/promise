# Phase 0 D级数据验证 — 一键脚本
# 锦言方案 · 莉莉实现 | 2026-05-26
# 验证R1-R10中4项D级数据声称是否在Promise自有数据上成立
# 用法: python phase0_verify.py [V1|V2|V3|V4|all]

import pandas as pd, numpy as np, os, sys, time, json, warnings
warnings.filterwarnings('ignore')

DATA_DIR = r'D:\PromiseDB\tushare\daily'
YEARS = range(2010, 2026)  # 2010-2025 (2026数据未完整)
RESULT_DIR = r'D:\project\A股投资\回测数据\phase0'

os.makedirs(RESULT_DIR, exist_ok=True)

def load_all_data():
    """加载全市场日线 2010-2025（跳过_full备份文件）"""
    frames = []
    for y in YEARS:
        f = os.path.join(DATA_DIR, f'daily_{y}.parquet')
        if os.path.exists(f):
            frames.append(pd.read_parquet(f))
    if not frames:
        print("ERROR: 未找到数据文件。检查 D:/PromiseDB/tushare/daily/")
        sys.exit(1)
    df = pd.concat(frames, ignore_index=True)
    df = df.sort_values(['ts_code', 'trade_date'])
    print(f"  数据加载: {len(df)}行, {df['ts_code'].nunique()}只股票, {df['trade_date'].nunique()}交易日")
    return df

def market_state(df_idx, date):
    """判定市场状态: 牛市/熊市/震荡 — 基于沪深300 MA5 vs MA60"""
    # 简化版: 用全市场等权均价近似沪深300
    d = df_idx[df_idx['trade_date'] <= date].tail(60)
    if len(d) < 60:
        return '数据不足'
    ma5 = d['close'].tail(5).mean()
    ma60 = d['close'].mean()
    if ma5 > ma60 * 1.03:
        return '牛市'
    elif ma5 < ma60 * 0.97:
        return '熊市'
    else:
        return '震荡'

# ============================================================
# V4: 70%真突破回踩MA20验证 (最快, ~2h)
# ============================================================
def verify_v4(df):
    """验证: 突破20日高点后15日内回踩MA20的概率"""
    print("\n" + "=" * 60)
    print("V4: 突破回踩MA20概率验证")
    print("=" * 60)
    t0 = time.time()

    codes = df['ts_code'].unique()
    results = {'total_breakouts': 0, 'pullback_hit': 0, 'details': []}
    sample_codes = np.random.choice(codes, size=min(50, len(codes)), replace=False)

    for ci, code in enumerate(sample_codes):
        g = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        if len(g) < 80: continue
        c = g['close'].values
        h = g['high'].values
        ma20 = pd.Series(c).rolling(20).mean().values

        for i in range(60, len(g) - 15):
            # 突破定义: close > 前20日最高价 (不含今日)
            hh20_before = h[i-20:i].max()
            if c[i] <= hh20_before: continue
            if np.isnan(ma20[i]): continue

            results['total_breakouts'] += 1
            # 未来15日是否触达MA20
            hit = False
            hit_day = 0
            for j in range(1, 16):
                if i + j >= len(g): break
                if np.isnan(ma20[i+j]): continue
                if c[i+j] <= ma20[i+j] * 1.01:  # 1%容差
                    hit = True
                    hit_day = j
                    break
            if hit:
                results['pullback_hit'] += 1

        if (ci + 1) % 10 == 0:
            elapsed = time.time() - t0
            rate = results['pullback_hit'] / max(results['total_breakouts'], 1) * 100
            print(f"  [{ci+1}/{len(sample_codes)}] {results['total_breakouts']}次突破, "
                  f"回踩率{rate:.1f}% | {elapsed:.0f}s")

    elapsed = time.time() - t0
    rate = results['pullback_hit'] / max(results['total_breakouts'], 1) * 100
    passed = rate >= 55  # 远低于70%但足够有用

    print(f"\n  V4 结论: 回踩率 {rate:.1f}% (声称70%) | 偏差 {(rate-70):+.1f}pp")
    print(f"  判定: {'通过(≥55%)' if passed else '不通过(<55%)'} | 耗时 {elapsed:.0f}s")

    with open(os.path.join(RESULT_DIR, 'v4_pullback.json'), 'w') as f:
        json.dump({'claim': '70%', 'actual': round(rate, 1), 'samples': results['total_breakouts'],
                   'passed': passed, 'elapsed_s': round(elapsed)}, f, ensure_ascii=False)
    return passed

# ============================================================
# V2: RSI各层级T+1胜率验证 (~3h)
# ============================================================
def verify_v2(df):
    """验证: RSI<30/25/20 各阈值下T+1日收盘>当日收盘的概率"""
    print("\n" + "=" * 60)
    print("V2: RSI T+1胜率验证")
    print("=" * 60)
    t0 = time.time()

    codes = df['ts_code'].unique()
    sample_codes = np.random.choice(codes, size=min(100, len(codes)), replace=False)
    thresholds = [30, 25, 20]
    stats = {t: {'signals': 0, 'wins': 0} for t in thresholds}

    for ci, code in enumerate(sample_codes):
        g = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        if len(g) < 30: continue
        c = g['close'].values

        # RSI(14) 计算
        deltas = np.diff(c, prepend=c[0])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = pd.Series(gains).rolling(14).mean().values
        avg_loss = pd.Series(losses).rolling(14).mean().values
        rs = np.divide(avg_gain, avg_loss, out=np.zeros_like(avg_gain), where=avg_loss != 0)
        rsi = 100 - 100 / (1 + rs)

        for i in range(20, len(g) - 1):
            if np.isnan(rsi[i]): continue
            for t in thresholds:
                if rsi[i] < t:
                    stats[t]['signals'] += 1
                    if c[i+1] > c[i]:
                        stats[t]['wins'] += 1

        if (ci + 1) % 20 == 0:
            print(f"  [{ci+1}/{len(sample_codes)}] RSI<30: {stats[30]['signals']}信号 "
                  f"胜率{stats[30]['wins']/max(stats[30]['signals'],1)*100:.1f}%")

    print(f"\n  V2 结论:")
    for t in thresholds:
        wr = stats[t]['wins'] / max(stats[t]['signals'], 1) * 100
        claim = {30: '52-55%', 25: '56-60%', 20: '60-65%'}[t]
        print(f"    RSI<{t}: 胜率{wr:.1f}% (声称{claim}) | {stats[t]['signals']}次信号")

    elapsed = time.time() - t0
    with open(os.path.join(RESULT_DIR, 'v2_rsi.json'), 'w') as f:
        json.dump({str(t): {'signals': stats[t]['signals'], 'win_rate': round(
            stats[t]['wins']/max(stats[t]['signals'],1)*100, 1)} for t in thresholds}, f, ensure_ascii=False)

# ============================================================
# V3: BB(20,2) vs BB(20,3) 下轨胜率对比 (~2h)
# ============================================================
def verify_v3(df):
    """验证: BB(20,2σ)和BB(20,3σ)下轨触达后5日胜率"""
    print("\n" + "=" * 60)
    print("V3: 布林带下轨胜率对比")
    print("=" * 60)
    t0 = time.time()

    codes = df['ts_code'].unique()
    sample_codes = np.random.choice(codes, size=min(80, len(codes)), replace=False)
    stats = {2: {'signals': 0, 'wins_5d': 0}, 3: {'signals': 0, 'wins_5d': 0}}

    for ci, code in enumerate(sample_codes):
        g = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        if len(g) < 40: continue
        c = g['close'].values
        ma20 = pd.Series(c).rolling(20).mean().values
        std20 = pd.Series(c).rolling(20).std().values

        for i in range(30, len(g) - 5):
            if np.isnan(ma20[i]) or np.isnan(std20[i]) or std20[i] == 0: continue
            for mult in [2, 3]:
                lower = ma20[i] - mult * std20[i]
                if c[i] <= lower:
                    stats[mult]['signals'] += 1
                    # 未来5日是否有收盘>当日收盘
                    future_high = c[i+1:i+6].max()
                    if future_high > c[i]:
                        stats[mult]['wins_5d'] += 1

        if (ci + 1) % 20 == 0:
            s2, s3 = stats[2]['signals'], stats[3]['signals']
            print(f"  [{ci+1}/{len(sample_codes)}] BB2:{s2}信号/{stats[2]['wins_5d']}胜 "
                  f"BB3:{s3}信号/{stats[3]['wins_5d']}胜")

    print(f"\n  V3 结论:")
    for mult in [2, 3]:
        wr = stats[mult]['wins_5d'] / max(stats[mult]['signals'], 1) * 100
        claim = {2: '50%', 3: '61%'}[mult]
        print(f"    BB(20,{mult}σ): 5日胜率{wr:.1f}% (声称{claim}) | {stats[mult]['signals']}次信号")

    elapsed = time.time() - t0
    with open(os.path.join(RESULT_DIR, 'v3_bb.json'), 'w') as f:
        json.dump({str(m): {'signals': stats[m]['signals'], 'win_rate_5d': round(
            stats[m]['wins_5d']/max(stats[m]['signals'],1)*100, 1)} for m in [2,3]}, f, ensure_ascii=False)

# ============================================================
# V1: 海龟突破策略验证 (最慢, ~4h)
# ============================================================
def verify_v1(df):
    """验证: 海龟双通道突破策略真实表现（简化版）"""
    print("\n" + "=" * 60)
    print("V1: 海龟突破策略回测验证")
    print("=" * 60)
    t0 = time.time()

    codes = df['ts_code'].unique()
    sample_codes = np.random.choice(codes, size=min(80, len(codes)), replace=False)

    all_trades = []
    for ci, code in enumerate(sample_codes):
        g = df[df['ts_code'] == code].sort_values('trade_date').reset_index(drop=True)
        if len(g) < 80: continue
        c = g['close'].values
        h = g['high'].values
        l = g['low'].values
        v = g['vol'].values
        # ATR(14) — 用numpy向量化计算，避免rolling apply的column访问问题
        tr = np.maximum(h[1:] - l[1:],
                        np.maximum(np.abs(h[1:] - c[:-1]),
                                   np.abs(l[1:] - c[:-1])))
        atr = np.zeros(len(g))
        atr[0] = tr[0] if len(tr) > 0 else 0
        for i in range(1, len(atr)):
            if i < 14:
                atr[i] = np.mean(tr[:i+1])
            else:
                atr[i] = (atr[i-1] * 13 + tr[i-1]) / 14

        pos = 0; entry_price = 0
        for i in range(60, len(g)):
            if pd.isna(atr[i]) or atr[i] <= 0: continue
            if pos == 0:
                # 入场: close突破20日最高价 + 量>20日均量×0.8
                hh20 = h[i-20:i].max()
                vol_ma20 = v[i-20:i].mean()
                if c[i] > hh20 and v[i] > vol_ma20 * 0.8:
                    entry_price = c[i]
                    stop_price = entry_price - 2 * atr[i]
                    pos = 1
            elif pos == 1:
                # 出场: 跌破10日最低价 或 触及止损
                ll10 = l[i-10:i].min()
                if c[i] < ll10 or l[i] <= stop_price:
                    pnl = (c[i] - entry_price) / entry_price
                    all_trades.append({'code': code, 'entry': entry_price, 'exit': c[i],
                                       'pnl_pct': pnl * 100, 'win': pnl > 0,
                                       'hold_days': 1})  # 简化: 不追踪持有时长
                    pos = 0

        if (ci + 1) % 20 == 0:
            elapsed = time.time() - t0
            wr = sum(1 for t in all_trades if t['win']) / max(len(all_trades), 1) * 100
            print(f"  [{ci+1}/{len(sample_codes)}] {len(all_trades)}笔交易, 胜率{wr:.1f}% | {elapsed:.0f}s")

    if not all_trades:
        print("  V1: 无有效交易")
        return

    n = len(all_trades)
    wr = sum(1 for t in all_trades if t['win']) / n * 100
    avg_win = np.mean([t['pnl_pct'] for t in all_trades if t['win']]) if any(t['win'] for t in all_trades) else 0
    avg_loss = abs(np.mean([t['pnl_pct'] for t in all_trades if not t['win']])) if any(not t['win'] for t in all_trades) else 1
    wl_ratio = avg_win / avg_loss if avg_loss else 0

    print(f"\n  V1 结论: {n}笔 | 胜率{wr:.1f}% (声称45.7%) | 盈亏比{wl_ratio:.1f}:1 (声称5.3:1)")
    print(f"    平均盈利+{avg_win:.1f}% | 平均亏损-{avg_loss:.1f}%")

    # 形态判定
    if wr >= 35 and wl_ratio >= 2.0:
        verdict = '形态A: 核心模式'
    elif wr < 30 or wl_ratio < 1.5:
        verdict = '形态B: 辅助/降级'
    else:
        verdict = '灰色地带: 需莉莉裁决'

    print(f"    判定: {verdict}")

    elapsed = time.time() - t0
    with open(os.path.join(RESULT_DIR, 'v1_turtle.json'), 'w') as f:
        json.dump({'trades': n, 'win_rate': round(wr, 1), 'wl_ratio': round(wl_ratio, 1),
                   'avg_win_pct': round(avg_win, 1), 'avg_loss_pct': round(avg_loss, 1),
                   'verdict': verdict, 'elapsed_s': round(elapsed)}, f, ensure_ascii=False)

# ============================================================
# Main
# ============================================================
if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else 'V4'  # 默认跑最快的V4
    print(f"Phase 0 D级验证 | 目标: {target} | {time.strftime('%H:%M:%S')}")

    if not os.path.exists(DATA_DIR):
        print(f"ERROR: 数据目录不存在 {DATA_DIR}")
        print("检查: 1) E盘是否挂载 2) Tushare数据是否已拉取")
        sys.exit(1)

    df = load_all_data()

    if target == 'V4' or target == 'all':
        verify_v4(df)
    if target == 'V2' or target == 'all':
        verify_v2(df)
    if target == 'V3' or target == 'all':
        verify_v3(df)
    if target == 'V1' or target == 'all':
        verify_v1(df)

    print(f"\nPhase 0 完成 | {time.strftime('%H:%M:%S')}")
