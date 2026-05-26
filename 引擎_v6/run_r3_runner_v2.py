"""
R3 Full Backtest Runner v2
Runs 4 modes x 14 years, saves per-mode JSON.
Logs to run_r3_log.txt (ASCII-safe).
"""
import sys, os, json, time, traceback

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run_r3_log.txt')

def log(msg):
    ts = time.strftime('%H:%M:%S')
    line = f'[{ts}] {msg}'
    print(line, flush=True)
    with open(LOG_PATH, 'a', encoding='utf-8') as f:
        f.write(line + '\n')

# Must change to script dir so relative paths in reversal_engine work
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)
sys.path.insert(0, script_dir)

log('R3 Runner v2 starting')

from reversal_engine import run_multi_year, ST_CODES

def get_bank_codes():
    bank_codes = []
    with open(os.path.join(script_dir, 'bank_codes.txt'), 'r') as f:
        for line in f:
            line = line.strip()
            if line:
                bank_codes.append(line)
    return bank_codes

MODES = [
    'dual_low',
    'deep_value',
    'deep_value_ex_bank',
    'pb_below_1',
]

for mode in MODES:
    out_path = os.path.join(script_dir, f'reversal_results_hold40_{mode}.json')

    # Skip if already exists with results
    if os.path.exists(out_path):
        with open(out_path, 'r') as f:
            content = f.read()
        if content and '"total_pnl"' in content:
            log(f'SKIP {mode} - already has results')
            continue

    log(f'START {mode}')
    t0 = time.time()

    try:
        if mode == 'deep_value_ex_bank':
            bank_codes = get_bank_codes()
            orig_len = len(ST_CODES)
            ST_CODES.update(bank_codes)
            log(f'  ST_CODES: {orig_len} -> {len(ST_CODES)} (+{len(bank_codes)} banks)')
            results = run_multi_year(2012, 2025, hold=40, mode='deep_value')
            ST_CODES.difference_update(bank_codes)
        else:
            results = run_multi_year(2012, 2025, hold=40, mode=mode)

        elapsed = time.time() - t0
        log(f'DONE {mode} | {elapsed/60:.1f}min')

        # Convert numpy types to native Python for JSON
        def convert(v):
            if hasattr(v, 'item'):
                return v.item()
            return v

        clean = []
        for r in results:
            clean.append({k: convert(v) for k, v in r.items()})

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
        log(f'SAVED {out_path}')

    except Exception as e:
        log(f'FAIL {mode}: {e}')
        traceback.print_exc()

log('ALL DONE')
