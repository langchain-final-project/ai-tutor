"""Preview a SQLite student snapshot; --apply explicitly imports it into Neon."""

import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.neon_migration import migrate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--bank-seed', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    database = os.environ.get('NEON_DATABASE_URL')
    if not database:
        parser.error('NEON_DATABASE_URL is required; do not pass credentials as command arguments.')
    try:
        result = migrate(args.source, database, apply=args.apply, bank_seed=args.bank_seed)
    except Exception as error:
        # Driver errors can contain connection details; never print them here.
        parser.exit(1, f'Migration stopped ({type(error).__name__}); source data was not modified.\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
