"""Read-only, bounded dependency smoke test. Never reads learner rows or photo keys."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from time import monotonic

from dotenv import load_dotenv
import psycopg

from app.db.student_store import driver_dsn
from app.student_photo_r2 import R2PhotoStore
from .evaluate_tutor import percentiles


def neon():
    with psycopg.connect(driver_dsn(os.environ['NEON_DATABASE_URL']), connect_timeout=7) as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        conn.execute("SET LOCAL statement_timeout = '3s'")
        if conn.execute('SELECT 1').fetchone() != (1,):
            raise RuntimeError('probe')


def r2():
    store = R2PhotoStore.from_env()
    with store.client() as client:
        client.head_bucket(Bucket=store.bucket)


def probe(operation, workers, requests):
    def once(_):
        start = monotonic()
        try:
            operation()
        except Exception as exc:
            return type(exc).__name__
        return round((monotonic()-start)*1000, 2)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        readings = list(pool.map(once, range(requests)))
    return dict(requests=requests, workers=workers,
                ms=percentiles(v for v in readings if isinstance(v, float)),
                errors=[v for v in readings if isinstance(v, str)])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', choices=(1, 2, 4), type=int, default=2)
    parser.add_argument('--run', required=True, action='store_true')
    args = parser.parse_args()
    load_dotenv()
    report = {name: probe(op, args.workers, 2 * args.workers) for name, op in [('neon', neon), ('r2', r2)]}
    print(json.dumps(report, indent=2))
    raise SystemExit(int(any(row['errors'] for row in report.values())))
