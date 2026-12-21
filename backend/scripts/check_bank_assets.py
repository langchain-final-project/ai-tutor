# 현재 출제 대상 밖의 이미지까지 읽기 전용으로 점검

import argparse
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile
import zlib

from dotenv import load_dotenv
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from app.db.student_store import (DEFAULT_BANK, bank_connection, configured_problem_bank,
                                  configured_student_database, is_postgres)
from app.tutor.bank_assets import GRADES, SPLITS, archive_index, archive_status, read_question_png


def audit(database):
    # 압축을 풀기 전에 읽기 트랜잭션 종료
    with bank_connection(database) as bank:
        rows = bank.execute('SELECT grade, id FROM questions').fetchall()
    archives = archive_status()
    grades = {}
    unknown = sum(row[0] not in GRADES for row in rows)
    ok = not unknown and not archives['issues']
    for grade in GRADES:
        expected = {row[1] for row in rows if row[0] == grade}
        valid, invalid = set(), set()
        for split in SPLITS:
            key = f'{split[0]}S_{grade}'
            if key in archives['issues']:
                continue
            path, members = archive_index(grade, split)
            # ZIP은 파일마다 한 번만 열고 추천 API와 같은 기준으로 ID와 크기 확인
            with ZipFile(path) as archive:
                for ident, member in members.items():
                    try:
                        png = read_question_png(archive, member)
                        with Image.open(BytesIO(png), formats=['PNG']) as image:
                            image.verify()
                    except (BadZipFile, OSError, RuntimeError, ValueError, SyntaxError, zlib.error):
                        invalid.add(ident)
                    else:
                        valid.add(ident)
        missing = expected - valid - invalid
        grades[grade] = {
            'questions': len(expected), 'linked': len(expected & valid), 'missing': len(missing),
            'valid_images': len(valid), 'invalid_images': len(invalid),
            'examples': sorted(missing | invalid)[:5],
        }
        if not expected or missing or invalid:
            ok = False
    return {'status': 'ok' if ok else 'incomplete', 'bank': 'postgresql' if is_postgres(database) else 'sqlite',
            'archives': archives, 'grades': grades, 'unknown_grade': unknown}


def main():
    parser = argparse.ArgumentParser(description="문제은행의 학생 연습용 이미지 검사")
    parser.add_argument('--configured', action='store_true',
                        help='Read the actual student API bank instead of the offline SQLite seed')
    args = parser.parse_args()
    load_dotenv(ROOT / '.env')
    database = configured_problem_bank(configured_student_database(None)) if args.configured else DEFAULT_BANK
    try:
        result = audit(database)
    except Exception as exc:
        # 접속 정보와 내부 호스트 이름이 포함될 수 있어 DB 오류 원문 출력 제외
        print(json.dumps({'status': 'error', 'error': type(exc).__name__}))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] != 'ok')


if __name__ == '__main__':
    sys.exit(main())
