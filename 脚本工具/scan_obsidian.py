import os, datetime, sys

TODAY = "2026-05-26"
for vault_name, vault_path in [
    ("knowledge", r"D:\Obsidian\林祖宇全域知识库"),
    ("medical", r"D:\Obsidian\医学文献库"),
]:
    print(f"\n=== {vault_name} ===")
    today_new, yesterday_new, this_week = [], [], []
    for root, dirs, files in os.walk(vault_path):
        if '.obsidian' in root or '.trash' in root:
            continue
        for f in files:
            if f.endswith('.md'):
                fp = os.path.join(root, f)
                mtime = os.path.getmtime(fp)
                ctime = os.path.getctime(fp)
                size = os.path.getsize(fp)
                mt = datetime.datetime.fromtimestamp(mtime)
                ct = datetime.datetime.fromtimestamp(ctime)
                rel = os.path.relpath(fp, vault_path)
                if mt.strftime('%Y-%m-%d') == TODAY or ct.strftime('%Y-%m-%d') == TODAY:
                    today_new.append((rel, mt, ct, size))
                if mt.strftime('%Y-%m-%d') == '2026-05-25':
                    yesterday_new.append((rel, mt, ct, size))
                if (datetime.datetime.now() - mt).days <= 7:
                    this_week.append((rel, mt, ct, size))
    
    today_new.sort(key=lambda x: x[1], reverse=True)
    print(f"  Today: {len(today_new)} new/modified")
    for r, m, c, s in today_new[:20]:
        act = "NEW" if c.strftime('%Y-%m-%d') == TODAY else "MOD"
        print(f"    [{act}] {r} ({s}B)")
    
    print(f"  Yesterday: {len(yesterday_new)}")
    print(f"  This week: {len(this_week)}")
    
    inbox = os.path.join(vault_path, 'inbox')
    if os.path.exists(inbox):
        items = [f for f in os.listdir(inbox) if f.endswith('.md')]
        print(f"  INBOX: {len(items)} pending")
        for f in items: print(f"    - {f}")
    else:
        print(f"  INBOX: not found")
