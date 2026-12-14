"""Read question PNGs from the original question archives, never answer archives."""

from functools import lru_cache
import os
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from app.db.raw_problem_data import DEFAULT_DATASET_ROOT, ROOT, png_dimensions


QUESTION_ID = re.compile(r'M([123])_[12]_[0-9]{2}_[0-9]{5}_[0-9]{5}\.png')
GRADES = (1, 2, 3)
SPLITS = ('Training', 'Validation')


def _archive_path(grade, split):
    # Keep relative paths stable when started from backend/ or a service manager.
    configured = os.getenv('DIDGO_DATASET_ROOT', '').strip()
    root = ROOT / Path(configured).expanduser() if configured else DEFAULT_DATASET_ROOT
    folder = root / '3.개방데이터/1.데이터' / split / '01.원천데이터'
    filename = f'{split[0]}S_1.문제_중학교_{grade}학년.zip'
    nested = folder / f'중{grade}' / filename
    return nested if nested.is_file() else folder / filename


@lru_cache(maxsize=12)
def _members(path, version, grade):
    names = {}
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename.rsplit('/', 1)[-1]
            match = QUESTION_ID.fullmatch(name)
            if match and int(match[1]) == grade and 0 < entry.file_size <= 20_000_000:
                names.setdefault(name, []).append(entry.filename)
    return {name: values[0] for name, values in names.items() if len(values) == 1}


def archive_index(grade, split):
    """Only the central directory is read at startup. Never scan answer or label ZIPs."""
    if grade not in GRADES or split not in SPLITS:
        raise ValueError('지원하지 않는 학년 또는 원본 구분입니다.')
    path = _archive_path(grade, split)
    stat = path.stat()
    return path, _members(path, (stat.st_size, stat.st_mtime_ns, stat.st_ino), grade)


def archive_status():
    indexed, issues = {}, {}
    for grade in GRADES:
        for split in SPLITS:
            key = f'{split[0]}S_{grade}'
            try:
                _, members = archive_index(grade, split)
                if members:
                    indexed[key] = len(members)
                else:
                    issues[key] = 'no_question_images'
            except FileNotFoundError:
                issues[key] = 'missing'
            except (OSError, BadZipFile, ValueError, RuntimeError):
                issues[key] = 'unreadable'
    return {'status': 'incomplete' if issues else 'ready', 'indexed': indexed, 'issues': issues}


def question_asset(question_id):
    match = QUESTION_ID.fullmatch(question_id) if isinstance(question_id, str) else None
    if not match:
        return None
    for split in SPLITS:
        try:
            path, members = archive_index(int(match[1]), split)
        except (OSError, BadZipFile, ValueError, RuntimeError):
            continue
        member = members.get(question_id)
        if member:
            return path, member
    return None


def read_question_png(archive, member):
    content = archive.read(member)
    width, height = png_dimensions(content)
    if width * height > 20_000_000:
        raise ValueError('문제은행 그림의 크기를 확인해 주세요.')
    return content


def question_image(question_id):
    asset = question_asset(question_id)
    if asset is None:
        raise ValueError('문제은행 원본 그림을 찾지 못했어요.')
    with ZipFile(asset[0]) as archive:
        return read_question_png(archive, asset[1])
