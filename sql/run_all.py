"""Run every answer SQL file against the cleaned DuckDB database.
Usage: python sql/run_all.py  (after python cleaning/clean.py has built work/zippto.duckdb)
"""
import glob, os, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.environ.get("ZIPPTO_DB", os.path.join(ROOT, "work", "zippto.duckdb"))

if not os.path.exists(DB):
    sys.exit("Database not found at " + DB + " - run `python cleaning/clean.py` first.")

con = duckdb.connect(DB, read_only=True)
for f in sorted(glob.glob(os.path.join(HERE, "q*.sql"))) + sorted(glob.glob(os.path.join(HERE, "m*.sql"))):
    name = os.path.basename(f)
    sql = open(f).read()
    print("=" * 70)
    print(name)
    # strip '--' comment lines before splitting: prose comments contain semicolons
    # (e.g. "...created_at; every one of them..."), which broke q09/q11/m1_margin
    sql_nc = "\n".join(ln for ln in sql.splitlines() if not ln.strip().startswith("--"))
    stmts = [s.strip() for s in sql_nc.split(";") if s.strip()]
    for s in stmts:
        try:
            res = con.execute(s)
            rows = res.fetchall()
            cols = [d[0] for d in res.description]
            print(" | ".join(cols))
            for row in rows:
                print(" | ".join(str(x) for x in row))
        except Exception as e:
            print("(statement skipped: %s)" % e)
