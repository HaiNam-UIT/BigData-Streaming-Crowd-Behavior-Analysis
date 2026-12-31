"""Offline checks for the handoff. No private labels or model weights required."""
import hashlib
import zipfile

import pytest

from evaluation import verify_submission as check


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def inventory(files):
    return ''.join(f'{digest(blob)}  {name}\n' for name, blob in files.items()).encode()


def tiny_package(monkeypatch):
    base = {f'base/{i}': str(i).encode() for i in range(178)}
    extra = {f'updates/{i}': str(i).encode() for i in range(14)}
    extra[check.BASE] = inventory(base)
    pins = {check.INDEX: inventory(extra), check.RESULT: b'report'}
    monkeypatch.setattr(check, 'PINS', {k: digest(v) for k, v in pins.items()})
    return base | extra | pins


@pytest.mark.parametrize('prefix', [None, '', 'SE363_NHOM19/'])
def test_use_only_listed_inputs(tmp_path, monkeypatch, prefix):
    files = tiny_package(monkeypatch)
    source = tmp_path / 'source'
    package = files | {'other/notes.txt': b'not part of the evidence'}
    if prefix is None:
        for path, content in package.items():
            (source / path).parent.mkdir(exist_ok=True, parents=True)
            (source / path).write_bytes(content)
    else:
        with zipfile.ZipFile(source, 'w') as archive:
            for path, content in package.items():
                archive.writestr(prefix + path, content)
    target = tmp_path / 'out'
    check.stage_download(source, target)
    assert {p.relative_to(target).as_posix(): p.read_bytes()
            for p in target.rglob('*') if p.is_file()} == files


@pytest.mark.parametrize('file', [check.INDEX, check.RESULT, check.BASE, 'base/17', 'updates/7'])
def test_changed_data_stops_before_staging(tmp_path, monkeypatch, file):
    files = tiny_package(monkeypatch)
    files[file] += b'x'
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        check.stage(files.__getitem__, tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_missing_file_stops_before_staging(tmp_path, monkeypatch):
    files = tiny_package(monkeypatch)
    del files['base/17']
    with pytest.raises(ValueError, match='Download incomplete, missing base/17'):
        check.stage(files.__getitem__, tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


@pytest.mark.parametrize('zipped', [True, False])
def test_split_drive_download_names_missing_file(tmp_path, monkeypatch, zipped):
    files = tiny_package(monkeypatch)
    del files['base/17']
    source = tmp_path / 'source'
    if zipped:
        with zipfile.ZipFile(source, 'w') as archive:
            for path, content in files.items():
                archive.writestr('SE363_NHOM19/' + path, content)
    else:
        for path, content in files.items():
            (source / path).parent.mkdir(exist_ok=True, parents=True)
            (source / path).write_bytes(content)
    with pytest.raises(ValueError, match='Download incomplete, missing base/17'):
        check.stage_download(source, tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_wrong_folder_is_explained(tmp_path):
    (tmp_path / 'SE363_NHOM19').mkdir()
    with pytest.raises(ValueError, match='pass the SE363_NHOM19 folder itself'):
        check.stage_download(tmp_path, tmp_path / 'out')


@pytest.mark.parametrize('name', ['../x', '/abs', r'C:\x', 'a/../b'])
def test_manifest_only_allows_relative_paths(name):
    with pytest.raises(ValueError, match='Invalid entry'):
        check.manifest(inventory({name: b'x'}))


def test_published_alert_scores_and_spark_reference():
    windows, episodes, thresholds, minute = [
        check.rows(check.SUMMARY/name)[1:] for name in
        ('39_diem_10_giay.csv', '40_diem_theo_dot.csv', '40_kiem_tra_nguong.csv',
         'minute_reference.csv')]
    assert len(windows) == 9 and len(episodes) == 3 and len(thresholds) == 6
    assert all(row[3] == '245' for row in windows)
    assert [row[4:9] for row in windows if row[2]=='union'] == [
        ['95', '16', '14', '2', '81'], ['21', '16', '13', '3', '8'], ['18', '16', '13', '3', '5']]
    assert [row[2:7] for row in thresholds if row[0]=='union'] == [['13', '12', '10', '2', '3']]*2
    assert {row[1] for row in minute} == {f'CAM{i:02d}' for i in range(1,8)}
    assert len(minute) == 7 and all(row[7:9] == ['600','0'] for row in minute)
