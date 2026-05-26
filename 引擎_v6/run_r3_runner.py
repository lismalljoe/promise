"""
R3 Runner: run all 5 modes x 14 years, save per-mode JSON
Encoding-safe version for Windows
"""
import sys, os, json, time
os.environ['PYTHONIOENCODING'] = 'utf-8'
sys.stdout.reconfigure(encoding='utf-8') if hasattr(sys.stdout, 'reconfigure') else None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from reversal_engine import run_multi_year, print_summary, ST_CODES

RESULTS_DIR = os.path.dirname(os.path.abspath(__file__))

def get_bank_codes():
    bank_codes = []
    path = os.path.join(RESULTS_DIR, 'bank_codes.txt')
    with open(path, 'r') as f:
        for line in f:
            line = line.strip()
            if line:
                bank_codes.append(line)
    return bank_codes

MODES = [
    ('dual_low', None),
    ('deep_value', None),
    ('deep_value_ex_bank', 'bank_expand'),
    ('pb_below_1', None),
]

def run_and_save(mode, label, years=range(2012, 2026)):
    out_path = os.path.join(RESULTS_DIR, f'reversal_results_hold40_{mode}.json')

    if os.path.exists(out_path):
        with open(out_path, 'r') as f:
            content = f.read()
        if content and '"return_pct"' in content:
            print(f"[SKIP] {mode} already has results")
            return True

    print(f"\n{'='*60}")
    print(f"[RUN] {mode} | {years}")
    print(f"{'='*60}")
    start = time.time()

    try:
        if label == 'bank_expand':
            bank_codes = get_bank_codes()
            orig_len = len(ST_CODES)
            ST_CODES.update(bank_codes)
            print(f'  ST_CODES expanded: {orig_len} -> {len(ST_CODES)} (+{len(bank_codes)} banks)')
            results = run_multi_year(2012, 2025, hold=40, mode='deep_value')
            ST_CODES.difference_update(bank_codes)
        else:
            results = run_multi_year(2012, 2025, hold=40, mode=mode)

        elapsed = time.time() - start
        print(f"\n[DONE] {mode} | {elapsed/60:.1f}min")

        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"[SAVED] {out_path}")
        return True

    except Exception as e:
        print(f"[FAIL] {mode}: {e}")
        import traceback
        traceback.print_exc()
        return False

all_ok = True
for mode, label in MODES:
    ok = run_and_save(mode, label)
    if not ok:
        print(f"[WARN] {mode} failed")
        all_ok = False

print(f"\n{'='*60}")
print(f"ALL DONE | {'OK' if all_ok else 'SOME FAILED'}")
print(f"{'='*60}")
