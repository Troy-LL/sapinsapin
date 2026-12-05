import csv
from datetime import datetime, timezone
from pathlib import Path


def append_listener_pick(
    path: Path,
    *,
    tester: str,
    line_id: str,
    pick: str,
    chosen_text: str,
    note: str,
    backend: str,
    hosted_voice: str,
    voice_settings: str,
    candidate_labels: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow([
                "timestamp_utc",
                "tester",
                "line_id",
                "pick",
                "chosen_respelling",
                "note",
                "backend",
                "hosted_voice",
                "voice_settings",
                "candidate_labels",
            ])
        w.writerow([
            datetime.now(timezone.utc).isoformat(),
            tester.strip(),
            line_id,
            pick,
            chosen_text,
            note or "",
            backend,
            hosted_voice if backend == "hosted" else "",
            voice_settings,
            candidate_labels,
        ])