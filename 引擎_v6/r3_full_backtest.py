"""
R3 full backtest: 5 modes serial
2026-05-26 | 莉莉-20260526-005
"""
import os, sys, json, time, io
from datetime import datetime

# Sanitize stdout: replace non-ASCII before it hits the pipe
_orig_stdout = sys.stdout
class AsciiSafeStream(io.TextIOBase):
    def write(self, s):
        if isinstance(s, str):
            _orig_stdout.write(s.encode('ascii', errors='replace').decode('ascii'))
        else:
            _orig_stdout.write(s)
        return len(s)
    def flush(self):
        _orig_stdout.flush()
sys.stdout = AsciiSafeStream()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reversal_engine import run_multi_year, ST_CODES

RESULTS_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(RESULTS_DIR, 'r3_backtest_log.txt')

# Reopen log file fresh
_log = open(LOG_FILE, 'w', encoding='utf-8')
_log.write('=== R3 full backtest %s ===\n' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))

MODES = [
    ('dual_low',            'dual_low'),
    ('deep_value',          'deep_value'),
    ('deep_value_ex_bank',  'deep_value_ex_bank'),
    ('pb_below_1',          'pb_below_1'),
    ('reversal',            'reversal'),
]

def log(msg):
    """Write to both stdout and log file. Use ascii only for stdout."""
    ts = datetime.now().strftime('%H:%M:%S')
    ascii_msg = msg.encode('ascii', errors='replace').decode('ascii')
    print('[%s] %s' % (ts, ascii_msg), flush=True)
    _log.write('[%s] %s\n' % (ts, msg))

def get_bank_codes():
    path = os.path.join(RESULTS_DIR, 'bank_codes.txt')
    with open(path, 'r') as f:
        return [line.strip() for line in f if line.strip()]

def run_mode(mode):
    out_path = os.path.join(RESULTS_DIR, 'reversal_results_hold40_%s.json' % mode)
    if os.path.exists(out_path):
        with open(out_path, 'r') as f:
            if '"cumulative_pnl"' in f.read():
                log('SKIP %s (exists)' % mode)
                return True

    log('START %s' % mode)
    start = time.time()
    try:
        if mode == 'deep_value_ex_bank':
            bank_codes = get_bank_codes()
            orig_len = len(ST_CODES)
            ST_CODES.update(bank_codes)
            log('ST_CODES: %d -> %d (+%d banks)' % (orig_len, len(ST_CODES), len(bank_codes)))
            results = run_multi_year(2012, 2025, hold=40, mode='deep_value')
            ST_CODES.difference_update(bank_codes)
        else:
            results = run_multi_year(2012, 2025, hold=40, mode=mode)

        elapsed = time.time() - start
        total_pnl = sum(r['total_pnl'] for r in results)
        total_trades = sum(r['trades'] for r in results)
        avg_wr = sum(r['win_rate'] for r in results) / len(results)

        log('DONE %s | %.1f min | trades=%d pnl=%d wr=%.1f%%' % (mode, elapsed/60, total_trades, total_pnl, avg_wr))

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        log('SAVED %s' % out_path)
        return True
    except Exception as e:
        log('FAIL %s: %s' % (mode, str(e)))
        import traceback
        traceback.print_exc()
        return False

def main():
    log('=' * 60)
    log('R3 full backtest | 5 modes serial')
    log('=' * 60)

    ok_count = 0
    for mode, _ in MODES:
        if run_mode(mode):
            ok_count += 1

    log('DONE: %d/5 modes OK' % ok_count)
    _log.close()
    return ok_count == 5

if __name__ == '__main__':
    main()
