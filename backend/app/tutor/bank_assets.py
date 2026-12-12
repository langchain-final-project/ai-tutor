"""Read question PNGs from the original question archives, never answer archives."""

from functools import lru_cache
import re
from zipfile import BadZipFile, ZipFile

from app.db.raw_problem_data import DEFAULT_DATASET_ROOT, png_dimensions


QUESTION_ID = re.compile(r'M([123])_[12]_[0-9]{2}_[0-9]{5}_[0-9]{5}\.png')


@lru_cache(maxsize=12)
def _members(path, version):
    names = {}
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename.rsplit('/', 1)[-1]
            if QUESTION_ID.fullmatch(name) and 0 < entry.file_size <= 20_000_000:
                names.setdefault(name, []).append(entry.filename)
    return {name: values[0] for name, values in names.items() if len(values) == 1}


def question_asset(question_id):
    match = QUESTION_ID.fullmatch(question_id) if isinstance(question_id, str) else None
    if not match:
        return None
    grade = match[1]
    base = DEFAULT_DATASET_ROOT / '3.개방데이터/1.데이터'
    paths = (base / f'Training/01.원천데이터/중{grade}/TS_1.문제_중학교_{grade}학년.zip',
             base / f'Validation/01.원천데이터/VS_1.문제_중학교_{grade}학년.zip')
    for path in paths:
        if not path.is_file():
            continue
        try:
            stat = path.stat()
            member = _members(str(path), (stat.st_size, stat.st_mtime_ns)).get(question_id)
        except (OSError, BadZipFile):
            continue
        if member:
            return path, member
    return None


def question_image(question_id):
    asset = question_asset(question_id)
    if asset is None:
        raise ValueError('문제은행 원본 그림을 찾지 못했어요.')
    with ZipFile(asset[0]) as archive:
        content = archive.read(asset[1])
    width, height = png_dimensions(content)
    if width * height > 20_000_000:
        raise ValueError('문제은행 그림의 크기를 확인해 주세요.')
    return content
