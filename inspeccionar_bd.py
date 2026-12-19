import sqlite3
con = sqlite3.connect("file:data/zion.db?mode=ro", uri=True)
for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
    cols = [f"{r[1]}:{r[2]}" for r in con.execute(f'PRAGMA table_info("{t}")')]
    n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    print(f"\n== {t} ({n} filas) ==\n  cols: {', '.join(cols)}")
    if n:
        try:
            print(f"  muestra: {str(con.execute(f'SELECT * FROM \"{t}\" LIMIT 1').fetchone())[:220]}")
        except sqlite3.Error:
            pass
con.close()
