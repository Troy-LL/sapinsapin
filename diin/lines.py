import csv
from pathlib import Path

FIELDNAMES = [
    "id",
    "plain",
    "tuldik",
    "respell_a",
    "respell_b",
    "respell_c",
    "meaning",
    "notes",
]


def read_lines(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        if "respell_a" not in row and "respelled" in row:
            row["respell_a"] = row["respelled"]
        for col in ("respell_b", "respell_c"):
            row.setdefault(col, "")
    return rows


def write_lines(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in FIELDNAMES})


def line_by_id(path: Path, line_id: str) -> dict | None:
    for row in read_lines(path):
        if row["id"].strip() == line_id:
            return row
    return None


def update_line(path: Path, line_id: str, **fields) -> None:
    rows = read_lines(path)
    found = False
    for row in rows:
        if row["id"].strip() == line_id:
            row.update(fields)
            found = True
            break
    if not found:
        raise KeyError(line_id)
    write_lines(path, rows)


def respell_candidates(row: dict) -> list[tuple[str, str]]:
    out = []
    for key in ("respell_a", "respell_b", "respell_c"):
        text = (row.get(key) or "").strip()
        if text:
            out.append((key, text))
    return out