"""Prepare, render and score a blind Boses evaluation."""

import argparse
import csv
import hashlib
import io
import json
import random
import re
import sys
import tempfile
import unicodedata
import uuid
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "data/boses_eval/candidates.json"
VARIANTS = ("plain", "tuldik", "hyphen_caps", "caps_only")
ROLES = ("reviewer", "stress", "tone_a", "tone_b")


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def normalized(text):
    return unicodedata.normalize("NFC", text.strip().casefold())


def validate(cases):
    ids, texts = set(), set()
    for group, n in (("stress", 5), ("reading", 10), ("tone", 10)):
        if len(cases[group]) != n:
            raise ValueError(f"{group} needs exactly {n} cases")
        for row in cases[group]:
            fields = ["id", "text"]
            if group != "tone":
                fields += ["target", "meaning", "tuldik"]
            if group == "stress":
                fields += list(VARIANTS[2:])
            if any(not isinstance(row.get(f), str) or not row[f].strip() for f in fields):
                raise ValueError(f"Missing candidate field in {row}")
            if row["id"] in ids or normalized(row["text"]) in texts:
                raise ValueError("Use unique case IDs and independent sentences across tasks")
            ids.add(row["id"])
            texts.add(normalized(row["text"]))
            if group != "tone":
                if len(target_pattern(row).findall(row["text"])) != 1:
                    raise ValueError(f"{row['id']}: target must appear exactly once as a word")
                bare = "".join(c for c in unicodedata.normalize("NFD", row["tuldik"])
                               if not unicodedata.combining(c))
                if normalized(bare) != normalized(row["target"]) or bare == row["tuldik"]:
                    raise ValueError(f"{row['id']}: expected a marked reading of the target")


def target_pattern(row):
    return re.compile(r"(?<!\w)" + re.escape(row["target"]) + r"(?!\w)")


def utterance(row, variant):
    if variant == "plain":
        return row["text"]
    return target_pattern(row).sub(lambda _: row[variant], row["text"])


def sheet(path, rows, answer):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=[*rows[0], answer])
        writer.writeheader()
        writer.writerows(rows)


def answers(path, expected, answer, choices=None):
    """Keep row order free, but bind every judgment to its original stimulus."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != [*expected[0], answer]:
            raise ValueError(f"Changed columns in {path}")
        rows = list(reader)
    by_id = {r["id"]: r for r in expected}
    result = {}
    for row in rows:
        value = row.pop(answer)
        if value is None or row["id"] in result or by_id.get(row["id"]) != row:
            raise ValueError(f"Duplicate, edited or foreign row in {path}")
        value = normalized(value)
        if value and choices and value not in choices:
            raise ValueError(f"{path}: {row['id']} needs one of {', '.join(choices)} or blank")
        result[row["id"]] = value
    if set(by_id) != set(result):
        raise ValueError(f"Missing row in {path}; leave unrated answers blank")
    return result


def sheets(key):
    cases = key["cases"]
    review, stress, tone = [], [], []
    for group, rows in cases.items():
        for row in rows:
            review.append({"id": row["id"], "suite": group, "sentence": row["text"],
                           "meaning": row.get("meaning", "casual conversation"),
                           "candidate": row.get("tuldik", ""),
                           "deliberate_spellings": " / ".join(row[v] for v in VARIANTS[2:])
                           if group == "stress" else ""})
    for clip, item in key["clips"].items():
        row = next(r for r in cases[item["suite"]] if r["id"] == item["case"])
        if item["suite"] == "stress":
            stress.append({"id": clip, "sentence": row["text"], "intended_sense": row["meaning"]})
        else:
            tone.append({"id": clip})
    reading = [{"id": r["id"], "sentence": r["text"], "target": r["target"]} for r in cases["reading"]]
    return review, stress, tone, reading


def prepare(run, source=CANDIDATES, primary="tuldik"):
    if run.exists() or primary not in VARIANTS[1:]:
        raise ValueError("Use a new run directory and one fixed non-plain treatment")
    cases = load(source)
    validate(cases)
    items = [{"suite": g, "case": r["id"], "variant": v, "text": utterance(r, v)}
             for g in ("stress", "tone") for r in cases[g]
             for v in (VARIANTS if g == "stress" else ("plain",))]
    rng = random.SystemRandom()
    rng.shuffle(items)
    key = {"primary": primary, "cases": cases,
           "clips": {uuid.uuid4().hex: item for item in items}}
    review, stress, tone, reading = sheets(key)
    run.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=run.parent) as tmp:
        packet = Path(tmp) / "packet"
        private, blind = packet / "private", packet / "blind"
        private.mkdir(parents=True)
        blind.mkdir()
        dump(private / "key.json", key)
        dump(private / "people.json", {role: {"id": "", "native_filipino": False} for role in ROLES})
        sheet(private / "language.csv", review, "approve")
        sheet(packet / "reading.csv", reading, "predicted_token")
        sheet(blind / "stress.csv", stress, "correct")
        sheet(blind / "tone_a.csv", tone, "casual")
        order_b = rng.sample(tone, len(tone))
        if order_b == tone:
            order_b.reverse()
        sheet(blind / "tone_b.csv", order_b, "casual")
        packet.rename(run)


def online_client():
    # Offline commands don't import the voice stack or need a service credential.
    sys.path.insert(0, str(ROOT))
    from diin.voice.boses import BosesClient
    return BosesClient()


def predict(run, dictionary):
    """Run the actual resolver on the blind input sheet; never read the answer key."""
    sys.path.insert(0, str(ROOT))
    from diin.pronunciation import reading_for

    path = run / "reading.csv"
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ["id", "sentence", "target", "predicted_token"]:
            raise ValueError("Invalid blind reading sheet")
        rows = list(reader)
    if any(row["predicted_token"] for row in rows):
        raise ValueError("Reading decisions already recorded; start a fresh run")
    for row in rows:
        row["predicted_token"] = reading_for(row["sentence"], row["target"], dictionary) or "ABSTAIN"
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        dest = Path(tmp) / "reading.csv"
        with dest.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        dest.replace(path)


def check_wav(blob):
    with wave.open(io.BytesIO(blob), "rb") as wav:
        n = wav.getnframes()
        if not n or len(wav.readframes(n)) != n * wav.getnchannels() * wav.getsampwidth():
            raise ValueError("Empty or truncated Boses WAV")


def probe(path, client):
    if path.exists():
        raise ValueError(f"Refusing to overwrite {path}")
    client.check()
    blob = client.speak("Kumusta, naririnig mo ba ako?")
    check_wav(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(blob)


def key_hash(run):
    return hashlib.sha256((run / "private/key.json").read_bytes()).hexdigest()


def load_key(run):
    key = load(run / "private/key.json")
    if any(not re.fullmatch("[0-9a-f]{32}", clip) for clip in key["clips"]):
        raise ValueError("Invalid clip ID in the evaluation key")
    return key


def render(run, client):
    fingerprint = key_hash(run)
    key = load_key(run)
    destination = run / "render"
    if destination.exists():
        raise ValueError("Run already rendered; do not mix audio/settings or reuse ballots")
    settings = client.check()
    # Publish audio + its receipt together. A failed request leaves no half-rated packet.
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        packet = Path(tmp) / "packet"
        audio = packet / "audio"
        audio.mkdir(parents=True)
        digests = {}
        for clip, item in key["clips"].items():
            blob = client.speak(item["text"])
            check_wav(blob)
            (audio / f"{clip}.wav").write_bytes(blob)
            digests[clip] = hashlib.sha256(blob).hexdigest()
        receipt = {"key_sha256": fingerprint, "wav_sha256": digests,
                   "model": settings["model"], "voice": settings["voice"]}
        dump(packet / "receipt.json", receipt)
        packet.rename(destination)


def rendered(run, key):
    file = run / "render/receipt.json"
    if not file.exists():
        return False
    receipt = load(file)
    if receipt["key_sha256"] != key_hash(run) or set(receipt["wav_sha256"]) != set(key["clips"]):
        raise ValueError("Key, treatment or render manifest changed; use a new run")
    for clip, digest in receipt["wav_sha256"].items():
        wav = run / f"render/audio/{clip}.wav"
        if not wav.is_file() or hashlib.sha256(wav.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Missing or changed audio for {clip}; do not reuse ratings")
    return True


def native_id(person):
    if person["native_filipino"] is True:
        return normalized(person["id"])
    return ""


def gate(approved, reviewer, requirements):
    if reviewer and "no" in approved:
        return {"status": "invalid", "reason": "native reviewer rejected stimulus; revise in a new run",
                "scores": None}
    missing = [reason for ok, reason in requirements if not ok]
    if not reviewer:
        missing.append("native language reviewer missing")
    if not all(v == "yes" for v in approved):
        missing.append("native stimulus review incomplete")
    if missing:
        return {"status": "pending", "reason": "; ".join(missing), "scores": None}
    return None


def result(passed, scores):
    return {"status": "passed" if passed else "failed", "scores": scores}


def stress_result(key, votes):
    by_case = {r["id"]: {} for r in key["cases"]["stress"]}
    for clip, item in key["clips"].items():
        if item["suite"] == "stress":
            by_case[item["case"]][item["variant"]] = votes[clip]
    labels = {("no", "yes"): "fix", ("yes", "no"): "regression",
              ("yes", "yes"): "tie_both_right", ("no", "no"): "tie_both_wrong"}
    comparisons = {}
    for variant in VARIANTS[1:]:
        cases = {label: [] for label in labels.values()}
        for case, rated in by_case.items():
            cases[labels[rated["plain"], rated[variant]]].append(case)
        comparisons[variant] = {label: len(ids) for label, ids in cases.items()} | {"cases": cases}
    return result(comparisons[key["primary"]]["fix"] >= 3, comparisons)


def score(run):
    private, blind = run / "private", run / "blind"
    key, people = load_key(run), load(private / "people.json")
    review, stress, tone, reading = sheets(key)
    choices = ("yes", "no")
    approvals = answers(private / "language.csv", review, "approve", choices)
    votes = answers(blind / "stress.csv", stress, "correct", choices)
    tone_votes = {role: answers(blind / f"{role}.csv", tone, "casual", choices)
                  for role in ("tone_a", "tone_b")}
    predictions = answers(run / "reading.csv", reading, "predicted_token")
    audio_ready = rendered(run, key)
    reviewers = {role: native_id(people[role]) for role in ROLES}

    def readiness(group, *conditions):
        return gate([approvals[r["id"]] for r in key["cases"][group]], reviewers["reviewer"], conditions)

    reading_gate = readiness("reading", (all(predictions.values()), "reading predictions incomplete"))
    if reading_gate is None:
        wrong = [r["id"] for r in key["cases"]["reading"]
                 if predictions[r["id"]] != normalized(r["tuldik"])]
        reading_gate = result(len(wrong) <= 2, {"correct": 10 - len(wrong), "total": 10, "wrong": wrong})
    stress_gate = readiness("stress", (audio_ready, "no rendered audio"),
                            (reviewers["stress"], "native stress listener missing"),
                            (all(votes.values()), "stress ratings incomplete"))
    if stress_gate is None:
        stress_gate = stress_result(key, votes)
    tone_gate = readiness("tone", (audio_ready, "no rendered audio"),
                          (reviewers["tone_a"] and reviewers["tone_b"] and
                           reviewers["tone_a"] != reviewers["tone_b"], "need two distinct native tone listeners"),
                          (all(all(v.values()) for v in tone_votes.values()), "tone ratings incomplete"))
    if tone_gate is None:
        counts = {role: sum(v == "yes" for v in votes_by_id.values())
                  for role, votes_by_id in tone_votes.items()}
        tone_gate = result(min(counts.values()) >= 8, counts)
    return {"primary_treatment": key["primary"], "reading": reading_gate,
            "stress": stress_gate, "tone": tone_gate}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    prep = subs.add_parser("prepare", help="create a fresh run and blank ballots (offline)")
    prep.add_argument("run", type=Path)
    prep.add_argument("--cases", type=Path, default=CANDIDATES)
    prep.add_argument("--primary", choices=VARIANTS[1:], default="tuldik")
    subs.add_parser("probe", help="check service and synthesize one WAV").add_argument("wav", type=Path)
    pred = subs.add_parser("predict", help="run Diin's reviewed dictionary on the blind reading sheet")
    pred.add_argument("run", type=Path)
    pred.add_argument("--dictionary", required=True, type=Path)
    subs.add_parser("render", help="render all blind WAVs with one Boses client").add_argument("run", type=Path)
    subs.add_parser("score", help="report evidence or pending gates as JSON (offline)").add_argument("run", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            prepare(args.run, args.cases, args.primary)
        elif args.action == "probe":
            probe(args.wav, online_client())
        elif args.action == "predict":
            predict(args.run, args.dictionary)
        elif args.action == "render":
            render(args.run, online_client())
        else:
            print(json.dumps(score(args.run), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, EOFError, wave.Error) as exc:
        parser.exit(1, f"{args.action}: {exc}\n")


if __name__ == "__main__":
    main()
