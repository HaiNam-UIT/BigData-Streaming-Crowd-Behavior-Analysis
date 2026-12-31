"""Replay SE363 Tasks 39, 40 and 42 from a Drive download using only Python 3.11+."""
import argparse
import csv
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BASE = '07_MO_HINH_VA_MA_KIEM_TRA/Kiem_tra/SHA256SUMS.txt'
CHECKS = '07_MO_HINH_VA_MA_KIEM_TRA/42_Kiem_tra_bo_nop/'
ALERTS = '06_CANH_BAO/39_40_Canh_bao/'
INDEX = CHECKS + '42_SHA256SUMS.txt'
RESULT = CHECKS + '42_ket_qua.csv'
SUMMARY = Path(__file__).resolve().parents[1] / 'docs' / 'evidence'
# Pin both independent entries. INDEX authenticates BASE and all new replay code.
PINS = {
    INDEX: '8a2e48232f6175e73b62d40f3a03831061d53672be8ff1a2320d9e5d9b657ef7',
    RESULT: 'bf78df55864bea19f4d5a2318eb8dd6219cb0fa8e4abf411873770f853c4e069',
}


def checked(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'SHA-256 mismatch: {name}')
    return data


def manifest(blob):
    entries = {}
    for line in blob.decode('utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if name in entries or any(part in ('', '.', '..') for part in name.split('/')) or any(c in name for c in ':\\'):
            raise ValueError(f'Invalid entry: {name}')
        entries[name] = digest
    return entries


def stage(read_file, target):
    """Copy only hash-verified files. Unrelated teammate files never enter the replay."""
    def read(name):
        try:
            return read_file(name)
        except (KeyError, FileNotFoundError):
            raise ValueError(f'Download incomplete, missing {name}. If Drive split it into several ZIPs, '
                             'extract them all into one folder and pass its SE363_NHOM19 folder') from None

    verified = {name: checked(read(name), pin, name) for name, pin in PINS.items()}
    updates = manifest(verified[INDEX])
    verified[BASE] = checked(read(BASE), updates[BASE], BASE)
    original = manifest(verified[BASE])
    if len(original) != 178 or len(updates) != 15 or original.keys() & updates.keys():
        raise ValueError('Unexpected manifest layout')
    for name, digest in (original | updates).items():
        if name not in verified:
            verified[name] = checked(read(name), digest, name)
    for name, data in verified.items():
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as handle:
            handle.write(data)


def stage_download(source, target):
    wrong_source = 'Download SE363_NHOM19 with both 06 and 07, including Task 42'
    if source.is_dir():
        if not (source / INDEX).is_file():
            raise ValueError(f'{wrong_source}, and pass the SE363_NHOM19 folder itself')
        stage(lambda name: (source / name).read_bytes(), target)
        return
    with zipfile.ZipFile(source) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError('Repeated ZIP entry')
        prefix = '' if INDEX in names else 'SE363_NHOM19/'
        if prefix + INDEX not in names:
            raise ValueError(wrong_source)
        stage(lambda name: archive.read(prefix + name), target)


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.reader(handle))


def verify(source):
    with tempfile.TemporaryDirectory(prefix='se363-check-') as work:
        root = Path(work) / 'submission'
        stage_download(source, root)
        for name in (RESULT, ALERTS+'39_diem_10_giay.csv', ALERTS+'40_diem_theo_dot.csv',
                     ALERTS+'40_kiem_tra_nguong.csv'):
            if rows(root / name) != rows(SUMMARY / Path(name).name):
                raise ValueError(f'GitHub summary differs from submission: {name}')
        subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8',
                        root / CHECKS / 'kiem_tra_sach.py'], cwd=root, check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Drive ZIP or extracted SE363_NHOM19 folder')
    verify(parser.parse_args().source)
