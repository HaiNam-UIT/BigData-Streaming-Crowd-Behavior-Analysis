"""Shared CSV validation for independent reviews. All writes are create-only."""
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
GT = ROOT / "data/own_data/plaza_01/session_001/annotations/gt_v1"
META = ["reviewer", "date_yyyy_mm_dd", "guideline_version", "notes"]


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"Missing/duplicate header in {path}")
        result = list(reader)
        if any(None in row or None in row.values() for row in result):
            raise ValueError(f"Malformed CSV in {path}")
        return result


def write(path, data, fields=None):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields or list(data[0]))
        writer.writeheader()
        writer.writerows(data)


def report(path, obj):
    text = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    with path.open("x", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def one(values, field):
    if len(values) != 1 or not next(iter(values)):
        raise ValueError(f"Expected one non-empty {field}")
    return next(iter(values))


def identify(data):
    name = one({r["reviewer"].strip().casefold() for r in data}, "reviewer")
    if re.search(r"\b(ai|codex|chatgpt|dot-ai)\b|^automated_model_", name):
        raise ValueError("AI review cannot be submitted as human")
    for r in data:
        stamp = date.fromisoformat(r["date_yyyy_mm_dd"])
        if stamp.isoformat() != r["date_yyyy_mm_dd"] or stamp > date.today():
            raise ValueError("Expected actual annotation date YYYY-MM-DD")
    return name, one({r["guideline_version"].strip() for r in data}, "guideline_version")


def number(value):
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError(f"Expected nonnegative integer, got {value!r}")
    return int(value)


def indexed(data, key):
    result = {}
    for row in data:
        k = key(row)
        if k in result:
            raise ValueError(f"Duplicate sample key {k}")
        result[k] = row
    return result
