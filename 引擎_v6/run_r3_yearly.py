"""
R3 Backtest: year-by-year incremental runner
Saves per-year results so even if interrupted, no data is lost.
Usage: python run_r3_yearly.py [mode] [start_year] [end_year]
   or: python run_r3_yearly.py all     (runs all 4 modes)
"""
import sys, os, json, time, traceback

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LOG_FILE = 'run_r3_yearly_log.txt'
RESULTS_DIR = os.path.dirname(os.path.abspath(__file__))

def log(msg):
    ts = time.strftime('%H:%M:%S')
    line = f'[{ts}] {msg}'
    with open(os.path.join(RESULTS_DIR, LOG_FILE), 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    print(line, flush=True)

log('='*60)
log('R3 Yearly Backtest Starting')

from reversal_engine import run_multi_year, ST_CODES

MODES = ['dual_low', 'deep_value', 'deep_value_ex_bank', 'pb_below_1']
YEARS = list(range(2012, 2026))

def get_bank_codes():
    bank_codes = []
    with open(os.path.join(RESULTS_DIR, 'bank_codes.txt'), 'r') as f:
        for line in f:
            line = line.strip()
            if line:
                bank_codes.append(line)
    return bank_codes

def load_existing(mode):
    """Load partial results if they exist"""
    path = os.path.join(RESULTS_DIR, f'reversal_results_hold40_{mode}.json')
    if os.path.exists(path):
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except:
            pass
    return []

def save_results(mode, results):
    path = os.path.join(RESULTS_DIR, f'reversal_results_hold40_{mode}.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    log(f'  [SAVE] {mode}: {len(results)} years saved')

def run_mode(mode):
    existing = load_existing(mode)
    done_years = {r['year'] for r in existing}
    log(f'{mode}: already have {sorted(done_years)}')

    if mode == 'deep_value_ex_bank':
        bank_codes = get_bank_codes()
        orig_len = len(ST_CODES)
        ST_CODES.update(bank_codes)
        log(f'  ST_CODES: {orig_len} -> {len(ST_CODES)} (+{len(bank_codes)} banks)')
        # For ex_bank, we pass mode='deep_value' to the engine but ST_CODES expanded
        engine_mode = 'deep_value'
    else:
        engine_mode = mode

    for year in YEARS:
        if year in done_years:
            continue

        log(f'  Year {year}...')
        t0 = time.time()
        try:
            results = run_multi_year(year, year, hold=40, mode=engine_mode)
            elapsed = time.time() - t0
            if results and len(results) > 0:
                r = results[0]
                # Clean numpy types
                clean_r = {k: (v.item() if hasattr(v, 'item') else v) for k, v in r.items()}
                existing.append(clean_r)
                save_results(mode, existing)
                log(f'    -> {year}: {clean_r["trades"]} trades, {clean_r["return_pct"]:+.2f}% ({elapsed:.0f}s)')
            else:
                # No trades for this year, save placeholder
                empty_r = {
                    'year': year, 'hold_period': 40, 'mode': mode,
                    'trades': 0, 'win_rate': 0, 'total_pnl': 0,
                    'return_pct': 0, 'avg_win': 0, 'avg_loss': 0,
                    'profit_factor': 0, 'max_drawdown': 0, 'avg_hold_days': 0, 'stop_hits': 0
                }
                existing.append(empty_r)
                save_results(mode, existing)
                log(f'    -> {year}: no trades ({elapsed:.0f}s)')
        except Exception as e:
            log(f'    [FAIL] {year}: {e}')
            traceback.print_exc()
            return False

    # Restore ST_CODES if we expanded for deep_value_ex_bank
    if mode == 'deep_value_ex_bank' and 'bank_codes' in dir():
        ST_CODES.difference_update(bank_codes)

    log(f'{mode}: COMPLETE - {len(existing)} years')
    return True

# Main
if len(sys.argv) >= 2 and sys.argv[1] != 'all':
    modes_to_run = [sys.argv[1]]
    if len(sys.argv) >= 4:
        YEARS = list(range(int(sys.argv[2]), int(sys.argv[3]) + 1))
else:
    modes_to_run = MODES

for mode in modes_to_run:
    ok = run_mode(mode)
    status = 'OK' if ok else 'FAIL'
    log(f'  [{status}] {mode}')

log('ALL DONE')
