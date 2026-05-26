"""
央企破净策略回测：PB<1央企 + 月线低点入场 + PB修复止盈
林祖宇提出 | 2026-05-27
"""
import pandas as pd
import numpy as np
import os, json

DAILY_DIR = '../数据/A股全市场日线/tushare'
BASIC_DIR = '../数据/A股全市场日线/daily_basic_parquet'
INDUSTRY_PATH = '../数据/shenwan_industry.csv'
STOCK_LIST_PATH = '../数据/A股全市场日线/meta/stock_list.csv'

INITIAL_CAPITAL = 20_000
PB_BUY_MAX = 1.0         # PB<1破净买入
PB_SELL_TARGET = 0.9     # PB修复到0.9以上止盈
MAX_HOLD_MONTHS = 24     # 最长持有2年
N_HOLD = 3               # 持有3只
EXCLUDE_PREFIXES = ['688', '300', '301', '8']  # 排除科创/创业/北交所
CAPITAL_DRAWDOWN_LIMIT = -0.15

# 央企关键词：实控人为国务院国资委的上市公司
# 通过名称前缀+已知央企集团名单识别
CENTRAL_SOE_KEYWORDS = [
    '中国', '中航', '中兵', '中船', '中核', '中广核',
    '航天', '航空', '兵器', '船舶',
    '国家电网', '南方电网', '华能', '华电', '大唐', '国电',
    '中石油', '中石化', '中海油',
    '中国移动', '中国联通', '中国电信',
    '宝钢', '鞍钢', '武钢', '中铝', '中国有色',
    '中化', '中国化工', '中国建材',
    '中国建筑', '中国中铁', '中国铁建', '中国交建', '中国中冶',
    '中国中车', '中国通号',
    '国药', '中国医药',
    '中粮', '中国中纺',
    '招商局', '中国外运',
    '华侨城', '保利', '中国金茂',
    '中国神华', '中煤',
    '中国国航', '中国东航', '中国南航',
    '中国重工', '中国动力',
    '中国电建', '中国能建',
    '中国信达', '中国华融',
    '中国旅游', '中国中免',
]

def is_central_soe(name):
    """判断是否央企：名称包含央企关键词"""
    if not isinstance(name, str):
        return False
    for kw in CENTRAL_SOE_KEYWORDS:
        if kw in name:
            return True
    return False


def load_data():
    """加载行业分类和上市日期"""
    ind_df = pd.read_csv(INDUSTRY_PATH)
    st_codes = set(ind_df[ind_df['name'].str.contains('ST|退市', na=False)]['ts_code'].tolist())

    code_to_name = {}
    code_to_industry = {}
    for _, row in ind_df.iterrows():
        code_to_name[row['ts_code']] = row['name']
        code_to_industry[row['ts_code']] = row['industry']

    # 上市日期
    list_df = pd.read_csv(STOCK_LIST_PATH)
    listing = {}
    for _, row in list_df.iterrows():
        parts = row['code'].split('.')
        if len(parts) == 2:
            ts_code = parts[1].upper() + '.' + parts[0].upper()
            listing[ts_code] = row['ipo_date']

    return st_codes, code_to_name, code_to_industry, listing


def load_pe_pb(year):
    """加载年度PE/PB数据"""
    import glob
    files = sorted(glob.glob(os.path.join(BASIC_DIR, f'basic_{year}*.parquet')))
    if not files:
        return None
    frames = []
    for f in files:
        df = pd.read_parquet(f)
        df['trade_date'] = df['trade_date'].astype(str)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def get_monthly_data(year):
    """获取月度OHLCV + PE/PB数据"""
    # 加载日线
    daily_path = os.path.join(DAILY_DIR, f'daily_{year}.parquet')
    if not os.path.exists(daily_path):
        return None
    daily = pd.read_parquet(daily_path)
    daily['trade_date'] = daily['trade_date'].astype(str)

    # 加载PE/PB
    basic = load_pe_pb(year)
    if basic is not None:
        daily = daily.merge(basic[['ts_code', 'trade_date', 'pe', 'pb']],
                          on=['ts_code', 'trade_date'], how='left')
    else:
        daily['pe'] = np.nan
        daily['pb'] = np.nan

    return daily


def run_backtest(start_year=2012, end_year=2025):
    """央企破净策略回测"""
    st_codes, code_to_name, code_to_industry, listing = load_data()

    capital = INITIAL_CAPITAL
    peak = INITIAL_CAPITAL
    meltdown = False
    yearly_results = []
    all_trades = []

    # 持仓跟踪
    holdings = {}  # ts_code -> {'buy_price':, 'buy_pb':, 'buy_date':, 'shares':, 'name':}

    for y in range(start_year, end_year + 1):
        if meltdown:
            yearly_results.append({
                'year': y, 'trades': 0, 'total_pnl': 0, 'capital': round(capital),
                'status': '熔断'
            })
            meltdown = False  # 熔断后次年恢复
            continue

        daily = get_monthly_data(y)
        if daily is None:
            continue

        # 先去年的持仓：检查是否需要卖出
        year_pnl = 0
        year_trades = 0
        year_wins = 0

        for code in list(holdings.keys()):
            h = holdings[code]
            # 取年末最后一天数据
            stock_data = daily[daily['ts_code'] == code].sort_values('trade_date')
            if len(stock_data) == 0:
                continue

            last_row = stock_data.iloc[-1]
            sell_price = last_row['close']
            pnl = (sell_price - h['buy_price']) * h['shares']

            # 检查止盈条件：PB修复到0.9以上
            exit_reason = '年末清仓'
            last_pb = last_row.get('pb', np.nan)
            if not np.isnan(last_pb) and last_pb >= PB_SELL_TARGET:
                exit_reason = f'PB修复({last_pb:.2f}>=0.9)'

            # 检查是否超期
            buy_month = int(h['buy_date'][4:6])
            current_month = 12
            months_held = (y - int(h['buy_date'][:4])) * 12 + (current_month - buy_month)
            if months_held >= MAX_HOLD_MONTHS:
                exit_reason = f'超期({months_held}月)'

            year_pnl += pnl
            year_trades += 1
            if pnl > 0:
                year_wins += 1

            all_trades.append({
                'ts_code': code, 'name': h['name'],
                'buy_date': h['buy_date'], 'sell_date': f'{y}1231',
                'buy_price': round(h['buy_price'], 2),
                'sell_price': round(sell_price, 2),
                'shares': h['shares'],
                'pnl': round(pnl),
                'return_pct': round(pnl / (h['buy_price'] * h['shares']) * 100, 1),
                'buy_pb': h.get('buy_pb', np.nan),
                'sell_pb': last_pb if not np.isnan(last_pb) else None,
                'exit_reason': exit_reason,
            })

        holdings.clear()
        capital += year_pnl
        peak = max(peak, capital)
        dd = (capital - peak) / peak

        # 熔断检查
        year_status = '正常'
        if dd <= CAPITAL_DRAWDOWN_LIMIT:
            meltdown_year = y
            year_status = '熔断触发'
            peak = capital  # 重置峰值

        # 选新的央企破净股（年初买入）
        year_buys = 0
        candidates = 0

        if year_pnl >= 0 or not (dd <= CAPITAL_DRAWDOWN_LIMIT and year_status == '正常'):
            # 正常年份：选股
            # 获取12个月的数据找月线低点
            monthly_lows = []
            for m in range(1, 13):
                month_data = daily[daily['trade_date'].str[4:6] == f'{m:02d}']
                if len(month_data) == 0:
                    continue

                # 每月最低收盘价日
                for code in month_data['ts_code'].unique():
                    code_data = month_data[month_data['ts_code'] == code].sort_values('trade_date')
                    if len(code_data) == 0:
                        continue

                    last_of_month = code_data.iloc[-1]
                    name = code_to_name.get(code, '')
                    pb = last_of_month.get('pb', np.nan)
                    pe = last_of_month.get('pe', np.nan)
                    close = last_of_month['close']

                    # 筛选：央企 + PB<1 + PE>0 + 非ST + 非排除板块
                    if not is_central_soe(name):
                        continue
                    if code in st_codes:
                        continue
                    prefix = code.split('.')[0][:3]
                    if any(prefix.startswith(p) for p in EXCLUDE_PREFIXES):
                        continue
                    if np.isnan(pb) or pb >= PB_BUY_MAX:
                        continue
                    if np.isnan(pe) or pe <= 0:
                        continue
                    if np.isnan(close) or close <= 0:
                        continue

                    # 检查上市满1年
                    if code in listing and listing[code]:
                        ipo = str(listing[code])
                        if ipo[:4] >= str(y):
                            continue

                    # 计算该月是否接近月线低点（close在月线最低10%区间）
                    month_low = code_data['close'].min()
                    month_high = code_data['close'].max()
                    if month_high > month_low:
                        position = (close - month_low) / (month_high - month_low)
                    else:
                        position = 0.5

                    candidates += 1
                    monthly_lows.append({
                        'code': code, 'name': name, 'month': m,
                        'close': close, 'pb': pb, 'pe': pe,
                        'industry': code_to_industry.get(code, ''),
                        'position': position,
                        'discount': (1 - pb),  # 破净深度
                    })

            # 选PB最低的N只（按月线位置排序优先低位）
            monthly_lows.sort(key=lambda x: (x['pb'], x['position']))
            seen = set()
            selected = []
            for s in monthly_lows:
                if s['code'] in seen:
                    continue
                if len(selected) >= N_HOLD:
                    break
                seen.add(s['code'])
                selected.append(s)

            # 买入
            for s in selected:
                lots = int(capital / N_HOLD / (s['close'] * 100)) * 1
                if lots < 1:
                    lots = 1
                cost = s['close'] * 100 * lots
                if cost > capital * 0.3:  # 单只不超过30%
                    lots = max(1, int(capital * 0.3 / (s['close'] * 100)))
                    cost = s['close'] * 100 * lots

                if cost <= capital:
                    capital -= cost
                    holdings[s['code']] = {
                        'buy_price': s['close'],
                        'buy_pb': s['pb'],
                        'buy_date': f'{y}{s["month"]:02d}01',
                        'shares': lots * 100,
                        'name': s['name'],
                    }
                    year_buys += 1

        yearly_results.append({
            'year': y, 'trades': year_trades + year_buys,
            'candidates': candidates, 'selected': year_buys,
            'total_pnl': round(year_pnl),
            'capital': round(capital),
            'status': year_status,
        })

    # 汇总
    total_pnl = sum(r['total_pnl'] for r in yearly_results)
    final_equity = INITIAL_CAPITAL + total_pnl
    n_years = end_year - start_year + 1
    active = sum(1 for r in yearly_results if r['trades'] > 0)
    cagr = (pow(final_equity / INITIAL_CAPITAL, 1 / n_years) - 1) * 100 if final_equity > 0 else -100

    print(f"\n{'='*60}")
    print(f"  央企破净策略 · 2012-2025")
    print(f"{'='*60}")
    print(f"  总PnL: {total_pnl:+,.0f}元")
    print(f"  终值: {final_equity:,.0f}元")
    print(f"  CAGR: {cagr:+.2f}%")
    print(f"  活跃年: {active}/{n_years}")
    print(f"  总交易: {len(all_trades)}笔")

    print(f"\n  {'年份':>6} {'交易':>5} {'候选':>5} {'买入':>4} {'盈亏':>10} {'权益':>10} {'状态'}")
    for r in yearly_results:
        pnl_str = f'{r["total_pnl"]:+,.0f}' if r['trades'] > 0 else '-'
        print(f"  {r['year']:>6} {r['trades']:>5} {r.get('candidates', 0):>5} "
              f"{r.get('selected', 0):>4} {pnl_str:>10} {r['capital']:>10,} {r['status']}")

    # 按股票统计
    stock_stats = {}
    for t in all_trades:
        code = t['ts_code']
        if code not in stock_stats:
            stock_stats[code] = {'pnl': 0, 'count': 0, 'name': t['name']}
        stock_stats[code]['pnl'] += t['pnl']
        stock_stats[code]['count'] += 1

    print(f"\n  持股分布:")
    for code, stats in sorted(stock_stats.items(), key=lambda x: x[1]['pnl'], reverse=True):
        print(f"    {code} {stats['name']}: {stats['count']}次 PnL={stats['pnl']:+,.0f}")

    # 保存
    result = {
        'mode': 'central_soe_pb',
        'cagr': round(cagr, 2),
        'total_pnl': total_pnl,
        'final_equity': final_equity,
        'active_years': active,
        'yearly': yearly_results,
        'trades': all_trades,
    }
    with open('central_soe_result.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n  已保存到 central_soe_result.json")


if __name__ == '__main__':
    run_backtest(2012, 2025)
