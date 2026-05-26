"""
R3 Compound Mode Full Backtest — 5 modes x 14 years
Runs in compound mode, captures ALL years (including 0-trade), computes proper CAGR.
"""
import sys, os, json, time, math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from reversal_engine import run_multi_year, INITIAL_CAPITAL

MODES = [
    'reversal',
    'dual_low',
    'deep_value',
    'deep_value_ex_bank',
    'pb_below_1',
]

def compute_cagr(results, n_years):
    """Compute true CAGR from chain-linked yearly returns."""
    # Filter out years with results data
    valid = [r for r in results if r['trades'] > 0]
    if len(valid) == 0:
        return 0.0
    # Total return over n_years
    total_pnl = sum(r['total_pnl'] for r in results)
    final_equity = INITIAL_CAPITAL + total_pnl
    if final_equity <= 0:
        return -100.0
    ratio = final_equity / INITIAL_CAPITAL
    if ratio <= 0:
        return -100.0
    cagr = (pow(ratio, 1 / n_years) - 1) * 100
    return round(cagr, 2)

import builtins

def print_flush(*args, **kwargs):
    """Print with immediate flush for piped output."""
    kwargs.pop('flush', None)
    builtins.print(*args, **kwargs, flush=True)

print = print_flush

def run_mode_compound(mode):
    """Run a single mode in compound mode, capturing all 14 years."""
    label = mode
    if mode == 'deep_value_ex_bank':
        from reversal_engine import ST_CODES
        bank_codes = []
        with open('bank_codes.txt', 'r') as f:
            bank_codes = [line.strip() for line in f if line.strip()]
        orig_len = len(ST_CODES)
        ST_CODES.update(bank_codes)
        print(f'  ST_CODES: {orig_len} -> {len(ST_CODES)} (+{len(bank_codes)} banks)')
        # Use 'deep_value' engine mode with expanded ST_CODES
        mode_name = 'deep_value'
    else:
        mode_name = mode

    # Track capital and peak across ALL years
    capital = INITIAL_CAPITAL
    peak = INITIAL_CAPITAL
    all_results = []
    active_years = 0

    for y in range(2012, 2026):
        try:
            from reversal_engine import ReversalEngine
            e = ReversalEngine(y, hold_period=40, mode=mode_name,
                             initial_capital=capital, peak_equity=peak)
            r = e.run()
        except Exception as ex:
            print(f'  ERROR {y}: {ex}')
            import traceback
            traceback.print_exc()
            continue

        if r:
            all_results.append(r)
            capital = capital + r['total_pnl']
            peak = max(peak, capital)
            active_years += 1
        else:
            # Year with no trades — still record
            all_results.append({
                'year': y, 'hold_period': 40, 'mode': mode_name,
                'trades': 0, 'win_rate': 0, 'total_pnl': 0,
                'return_pct': 0.0, 'avg_win': 0, 'avg_loss': 0,
                'profit_factor': 0, 'max_drawdown': 0,
                'avg_hold_days': 0, 'stop_hits': 0,
            })

    if mode == 'deep_value_ex_bank':
        from reversal_engine import ST_CODES
        ST_CODES.difference_update(bank_codes)

    return all_results, capital, active_years

def format_results(results, label):
    """Pretty-print results for a mode."""
    total_pnl = sum(r['total_pnl'] for r in results)
    total_trades = sum(r['trades'] for r in results)
    n_years = len(results)
    final_eq = INITIAL_CAPITAL + total_pnl
    cagr = compute_cagr(results, n_years)
    avg_wr = sum(r['win_rate'] for r in results if r['trades'] > 0) / max(1, sum(1 for r in results if r['trades'] > 0))
    active_yrs = sum(1 for r in results if r['trades'] > 0)
    mdd = min(r['max_drawdown'] for r in results if r['trades'] > 0) if any(r['trades'] > 0 for r in results) else 0

    print(f'\n{"="*70}')
    print(f'{label:^70}')
    print(f'{"="*70}')
    print(f'{"年份":>6} {"交易":>5} {"胜率":>7} {"总盈亏":>10} {"收益率":>8} {"最大回撤":>8}')
    print(f'-'*70)
    for r in results:
        if r['trades'] > 0:
            print(f'  {r["year"]:>6} {r["trades"]:>5} {r["win_rate"]:>6.1f}% {r["total_pnl"]:>+9.0f} {r["return_pct"]:>+7.2f}% {r["max_drawdown"]:>7.2f}%')
        else:
            print(f'  {r["year"]:>6} {"-":>5} {"-":>7} {"-":>10} {"熔断":>8} {"-":>8}')
    print(f'-'*70)
    print(f'  {n_years}年, {total_trades}笔交易, {active_yrs}年活跃')
    print(f'  总PnL: {total_pnl:+d}元 | 终值: {final_eq:.0f}元')
    print(f'  CAGR: {cagr:+.2f}% | 年均胜率: {avg_wr:.1f}% | 最大回撤: {mdd:.1f}%')
    if total_pnl > 0:
        print(f'  ** 正收益 ({total_pnl:+d}元) **')
    else:
        print(f'  ** 负收益 ({total_pnl:+d}元) **')
    print(f'{"="*70}')

    return {
        'mode': label,
        'years': n_years,
        'active_years': active_yrs,
        'trades': total_trades,
        'total_pnl': total_pnl,
        'final_equity': round(final_eq),
        'cagr': cagr,
        'avg_win_rate': round(avg_wr, 1),
        'max_drawdown': mdd,
        'yearly': results,
    }

if __name__ == '__main__':
    print(f'{"="*70}')
    print(f'R3 全量回测 — Compound模式 | 5模式×14年 | {time.strftime("%Y-%m-%d %H:%M:%S")}')
    print(f'{"="*70}')
    print(f'Fixes: P0-1(300/688排除已恢复) + P0-2(Compound模式)')
    print(f'')

    all_summaries = []

    for mode in MODES:
        print(f'\n[{mode}] 运行中...')
        t0 = time.time()
        results, final_capital, active = run_mode_compound(mode)
        elapsed = time.time() - t0
        summary = format_results(results, mode)
        summary['elapsed_min'] = round(elapsed/60, 1)
        all_summaries.append(summary)

        # Save
        out_path = f'reversal_results_hold40_{mode}.json'
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(summary['yearly'], f, ensure_ascii=False, indent=2)
        print(f'  [{mode}] 已保存至 {out_path} | {elapsed/60:.1f}分钟')

    # Summary table
    print(f'\n{"="*70}')
    print(f'R3 5模式对比汇总 — Compound模式')
    print(f'{"="*70}')
    print(f'{"模式":<20} {"年数":>4} {"活跃":>4} {"交易":>6} {"总PnL":>10} {"CAGR":>8} {"胜率":>6} {"耗时(分)":>8}')
    print(f'-'*70)
    for s in all_summaries:
        label = s['mode']
        pnl_str = f'{s["total_pnl"]:+d}'
        cagr_str = f'{s["cagr"]:+.2f}%'
        print(f'  {label:<20} {s["years"]:>4} {s["active_years"]:>4} {s["trades"]:>6} {pnl_str:>10} {cagr_str:>8} {s["avg_win_rate"]:>5.1f}% {s["elapsed_min"]:>7.1f}')
    print(f'{"="*70}')
