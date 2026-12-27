# SQLite 또는 PostgreSQL에 튜터 기록과 분리한 진단 기록 추가
# API 컨테이너에서 실행하는 명령은 python -m migrations.diagnostic_learning
from pathlib import Path
from app.db.solution_records import solution_connection
from app.db.student_store import configured_student_database
from app.db.diagnostics import migrate

if __name__ == '__main__':
    database = configured_student_database(str(Path(__file__).resolve().parents[2] / 'data/local/solution-flow.sqlite3'))
    with solution_connection(database, write=True) as connection:
        migrate(connection)
