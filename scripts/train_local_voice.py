#!/usr/bin/env python3
"""Prepare FLEURS fil_ph, train the local acoustic model, and export ONNX.

The learned weights are the acoustic model only. Waveform samples come from
Griffin-Lim on its log-mel, unless export-vocoder has added the MIT SpeechT5
HiFi-GAN graph. Run `prepare`, then `train`, then `export`. A GPU is optional:

    python scripts/train_local_voice.py prepare
    python scripts/train_local_voice.py train --steps 20000
    python scripts/train_local_voice.py export
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import random
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from diin.voice.acoustic import AcousticModel
from diin.voice.align import initial_durations, monotonic_durations
from diin.voice.melspec import N_MEL, SAMPLE_RATE, log_mel
from diin.voice.tagalog_text import PHONEMES, phoneme_ids, phonemize

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "local-tts"
VOICE = ROOT / "voices" / "grokbot-tl"
SEED = 30462
CHANNELS = 256
BLOCKS = 6
MAX_SECONDS = 20.0
DATASET = "google/fleurs"
DATASET_FILES = {
    "train_tsv": "data/fil_ph/train.tsv",
    "dev_tsv": "data/fil_ph/dev.tsv",
    "train_tar": "data/fil_ph/audio/train.tar.gz",
    "dev_tar": "data/fil_ph/audio/dev.tar.gz",
}


def _hf(name: str) -> Path:
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(DATASET, DATASET_FILES[name], repo_type="dataset"))


def _read_tsv(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        rows.append({
            "id": parts[0],
            "name": Path(parts[1]).name,
            "text": parts[3].strip() or parts[2].strip(),
            "samples": int(parts[5]),
            "gender": parts[6].strip().upper(),
        })
    return rows


def _trim(wav: np.ndarray) -> np.ndarray:
    frame = int(0.02 * SAMPLE_RATE)
    if len(wav) < frame * 2:
        return wav
    count = len(wav) // frame
    rms = np.sqrt(np.mean(np.square(wav[:count * frame].reshape(count, frame)), axis=1))
    hot = np.flatnonzero(rms > 0.008)
    if len(hot) == 0:
        return wav
    pad = int(0.05 * SAMPLE_RATE)
    start = max(0, int(hot[0]) * frame - pad)
    end = min(len(wav), int(hot[-1] + 1) * frame + pad)
    return wav[start:end]


def _write_clip(dest: Path, wav: np.ndarray, text: str) -> str | None:
    wav = _trim(np.asarray(wav, dtype=np.float32).reshape(-1))
    if len(wav) < int(0.6 * SAMPLE_RATE) or len(wav) > int(MAX_SECONDS * SAMPLE_RATE):
        return "length"
    if float(np.max(np.abs(wav))) < 1e-4:
        return "silent"
    try:
        symbols = phonemize(text)
        ids = phoneme_ids(text)
    except ValueError:
        return "text"
    mel = log_mel(wav)
    if mel.shape[0] < len(ids):
        return "short"
    try:
        durations = initial_durations(symbols, mel.shape[0])
    except ValueError:
        return "align"
    dest.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        dest,
        mel=mel.astype(np.float32),
        ids=np.asarray(ids, dtype=np.int16),
        dur=durations.astype(np.int16),
    )
    return None


def _means(paths: list[Path]) -> np.ndarray:
    totals = np.zeros((len(PHONEMES), N_MEL), dtype=np.float64)
    counts = np.zeros(len(PHONEMES), dtype=np.float64)
    for path in paths:
        data = np.load(path)
        mel, ids, dur = data["mel"], data["ids"], data["dur"]
        frame = 0
        for phoneme, length in zip(ids, dur):
            length = int(length)
            piece = mel[frame:frame + length]
            totals[int(phoneme)] += piece.sum(axis=0)
            counts[int(phoneme)] += length
            frame += length
    return totals / np.maximum(counts, 1.0)[:, None]


def _refine(paths: list[Path], rounds: int) -> None:
    for round_index in range(rounds):
        started = time.perf_counter()
        means = _means(paths)
        for path in paths:
            data = np.load(path)
            mel = data["mel"]
            ids = data["ids"].astype(np.int64)
            symbols = [PHONEMES[int(phoneme)] for phoneme in ids]
            cost = np.sum((mel[:, None, :] - means[ids][None, :, :]) ** 2, axis=2).T
            aligned = monotonic_durations(np.ascontiguousarray(cost))
            durations = initial_durations(symbols, mel.shape[0]) if aligned is None else aligned
            np.savez_compressed(path, mel=mel, ids=ids.astype(np.int16), dur=durations.astype(np.int16))
        print(f"align round {round_index + 1}/{rounds} in {time.perf_counter() - started:.1f}s", flush=True)


def _consume_tar(tar_path: Path, rows: list[dict], dest: Path, *, female_only: bool) -> dict:
    import soundfile as sf

    wanted = {}
    skipped_male = 0
    for row in rows:
        if female_only and row["gender"] != "FEMALE":
            skipped_male += 1
            continue
        wanted[row["name"]] = row
    reasons: dict[str, int] = {}
    kept = 0
    seconds = 0.0
    seen = set()
    with tarfile.open(tar_path, "r:gz") as archive:
        for member in archive:
            name = Path(member.name).name
            row = wanted.get(name)
            if row is None or not member.isfile():
                continue
            seen.add(name)
            raw = archive.extractfile(member).read()
            wav, rate = sf.read(io.BytesIO(raw), dtype="float32", always_2d=False)
            if int(rate) != SAMPLE_RATE:
                reasons["rate"] = reasons.get("rate", 0) + 1
                continue
            reason = _write_clip(dest / f"{row['id']}-{name}.npz", wav, row["text"])
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
                continue
            kept += 1
            seconds += len(np.asarray(wav)) / SAMPLE_RATE
            if kept % 200 == 0:
                print(f"  kept {kept}", flush=True)
    return {
        "kept": kept,
        "hours_before_trim": seconds / 3600,
        "skipped_male": skipped_male,
        "missing_audio": len(set(wanted) - seen),
        "rejected": reasons,
    }


def _hold_out(train_dir: Path, val_dir: Path, n_val: int = 40) -> list[str]:
    """Same-speaker validation. The official fil_ph dev split is a different pool."""
    paths = sorted(train_dir.glob("*.npz"))
    if len(paths) <= n_val + 10:
        return []
    rng = np.random.default_rng(SEED)
    chosen = sorted(int(index) for index in rng.choice(len(paths), n_val, replace=False))
    val_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for index in chosen:
        dest = val_dir / paths[index].name
        paths[index].replace(dest)
        names.append(dest.name)
    return names


def prepare(rounds: int) -> None:
    from collections import Counter

    train_rows = _read_tsv(_hf("train_tsv"))
    dev_rows = _read_tsv(_hf("dev_tsv"))
    dev_genders = dict(Counter(row["gender"] for row in dev_rows))
    # This snapshot's dev split is entirely male, so it is not a validation set
    # for the female voice. Hold out female train clips instead.
    print("reading train audio", flush=True)
    for split in ("train", "val"):
        folder = OUT / split
        if folder.exists():
            for stale in folder.glob("*.npz"):
                stale.unlink()
    train = _consume_tar(_hf("train_tar"), train_rows, OUT / "train", female_only=True)
    holdout = _hold_out(OUT / "train", OUT / "val", 40)
    train_paths = sorted((OUT / "train").glob("*.npz"))
    val_paths = sorted((OUT / "val").glob("*.npz"))
    print(f"refining {len(train_paths)} train clips", flush=True)
    _refine(train_paths, rounds)
    if val_paths:
        print(f"refining {len(val_paths)} val clips", flush=True)
        _refine(val_paths, rounds)
    snapshot = _hf("train_tsv").parents[2].name
    def hours(paths: list[Path]) -> float:
        frames = 0
        for path in paths:
            frames += int(np.load(path)["mel"].shape[0])
        # Center-padded mel frames are a little longer than the trimmed waveform.
        return frames * 256 / SAMPLE_RATE / 3600
    stats = {
        "dataset": DATASET,
        "config": "fil_ph",
        "license": "cc-by-4.0",
        "snapshot": snapshot,
        "gender": "FEMALE",
        "max_seconds": MAX_SECONDS,
        "train": train,
        "official_dev_gender_counts": dev_genders,
        "val_holdout_clips": holdout,
        "val_reason": (
            "Official fil_ph dev rows are not used as validation. "
            "A fixed 40-clip holdout comes from the female train pool."
        ),
        "train_clips": len(train_paths),
        "val_clips": len(val_paths),
        "train_mel_hours": hours(train_paths),
        "val_mel_hours": hours(val_paths),
        "align_rounds": rounds,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "prepare_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats, indent=2), flush=True)


def _crop(mel, ids, dur, rng, max_frames=240):
    """Take a run of whole phonemes. Splitting a phone made the duration target too short."""
    dur = np.asarray(dur)
    ids = np.asarray(ids)
    total = int(dur.sum())
    mel = np.asarray(mel)[:total]
    if total <= max_frames or len(dur) == 0:
        return mel, ids.astype(np.int64), dur.astype(np.int64)
    bounds = np.cumsum(dur)
    starts = bounds - dur
    begin = int(rng.integers(0, len(dur)))
    end = begin + 1
    frames = int(dur[begin])
    while end < len(dur) and frames + int(dur[end]) <= max_frames:
        frames += int(dur[end])
        end += 1
    if frames < 1:
        return None
    return (
        mel[int(starts[begin]):int(bounds[end - 1])],
        ids[begin:end].astype(np.int64),
        dur[begin:end].astype(np.int64),
    )


def _batch(examples, device):
    import torch

    max_phones = max(len(ids) for _, ids, _ in examples)
    max_frames = max(mel.shape[0] for mel, _, _ in examples)
    ids = torch.zeros(len(examples), max_phones, dtype=torch.long, device=device)
    durs = torch.zeros(len(examples), max_phones, dtype=torch.long, device=device)
    mels = torch.zeros(len(examples), max_frames, N_MEL, device=device)
    id_lens, mel_lens = [], []
    for index, (mel, phonemes, dur) in enumerate(examples):
        ids[index, :len(phonemes)] = torch.as_tensor(phonemes, device=device)
        durs[index, :len(dur)] = torch.as_tensor(dur, device=device)
        mels[index, :len(mel)] = torch.as_tensor(mel, device=device)
        id_lens.append(len(phonemes))
        mel_lens.append(len(mel))
    return ids, torch.tensor(id_lens, device=device), durs, mels, torch.tensor(mel_lens, device=device)


def _loss(model, batch):
    import torch

    ids, id_lens, durs, mels, mel_lens = batch
    hidden, log_duration = model.encode(ids)
    pred = torch.zeros_like(mels)
    for index in range(ids.shape[0]):
        length = int(id_lens[index])
        expanded = torch.repeat_interleave(hidden[index, :length], durs[index, :length].clamp(min=1), dim=0)
        frames = min(expanded.shape[0], int(mel_lens[index]))
        pred[index, :frames] = model.decode(expanded[:frames].unsqueeze(0))[0]
    frame_ids = torch.arange(mels.shape[1], device=mels.device)
    mel_mask = (frame_ids[None, :] < mel_lens[:, None]).unsqueeze(-1)
    mel_loss = ((pred - mels).abs() * mel_mask).sum() / (mel_mask.sum() * mels.shape[-1]).clamp(min=1)
    phone_ids = torch.arange(ids.shape[1], device=ids.device)
    dur_mask = phone_ids[None, :] < id_lens[:, None]
    target = torch.log(durs.clamp(min=1).float())
    dur_loss = (((log_duration - target) ** 2) * dur_mask).sum() / dur_mask.sum().clamp(min=1)
    return mel_loss + dur_loss, mel_loss.detach(), dur_loss.detach()


def _load_split(name: str) -> list[Path]:
    paths = sorted((OUT / name).glob("*.npz"))
    if not paths:
        raise SystemExit(f"No {name} clips. Run prepare first.")
    return paths


def train(steps: int, batch_size: int, device_name: str) -> None:
    import torch

    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    if device_name == "auto":
        device_name = "cuda" if torch.cuda.is_available() else "cpu"
    device = torch.device(device_name)
    torch.set_num_threads(min(4, os_cpu()))
    train_paths = _load_split("train")
    val_paths = _load_split("val")
    model = AcousticModel(len(PHONEMES), channels=CHANNELS, blocks=BLOCKS).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-4, betas=(0.9, 0.98), weight_decay=1e-6)
    rng = np.random.default_rng(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    best = float("inf")
    best_step = 0
    started = time.perf_counter()
    print(f"training {steps} steps on {device}, {model.parameter_count()} parameters, "
          f"{len(train_paths)} clips", flush=True)
    for step in range(1, steps + 1):
        warmup = min(1.0, step / 100)
        for group in optimizer.param_groups:
            group["lr"] = 3e-4 * warmup
        examples = []
        attempts = 0
        while len(examples) < batch_size:
            attempts += 1
            if attempts > batch_size * 50:
                raise SystemExit("Could not build a training batch from the prepared clips.")
            data = np.load(train_paths[int(rng.integers(0, len(train_paths)))])
            cropped = _crop(data["mel"], data["ids"], data["dur"], rng)
            if cropped is not None:
                examples.append(cropped)
        model.train()
        optimizer.zero_grad(set_to_none=True)
        loss, mel_loss, dur_loss = _loss(model, _batch(examples, device))
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        if step == 1 or step % 50 == 0:
            print(f"step {step} mel {float(mel_loss):.4f} dur {float(dur_loss):.4f} "
                  f"elapsed {time.perf_counter() - started:.0f}s", flush=True)
        if step % 250 == 0 or step == steps:
            val = _validate(model, val_paths, device, rng)
            print(f"val {step} mel {val:.4f}", flush=True)
            last = {"step": step, "val_mel_l1": val, "train_mel_l1": float(mel_loss)}
            torch.save({"model": model.state_dict(), **last,
                        "channels": CHANNELS, "blocks": BLOCKS}, OUT / "last.pt")
            if val < best:
                best = val
                best_step = step
                torch.save({"model": model.state_dict(), **last,
                            "channels": CHANNELS, "blocks": BLOCKS}, OUT / "best.pt")
    record = {
        "steps": steps,
        "best_step": best_step,
        "best_val_mel_l1": best,
        "final_train_mel_l1": last["train_mel_l1"],
        "final_val_mel_l1": last["val_mel_l1"],
        "train_seconds": time.perf_counter() - started,
        "device": str(device),
        "batch_size": batch_size,
        "channels": CHANNELS,
        "blocks": BLOCKS,
        "seed": SEED,
        "acoustic_parameters_pytorch": model.parameter_count(),
        "cpu": _cpu_name(),
        "cores": os_cpu(),
        "gpu": None,
    }
    (OUT / "train_stats.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2), flush=True)


def _validate(model, paths, device, rng) -> float:
    import torch

    model.eval()
    losses = []
    pick = paths if len(paths) <= 12 else [paths[int(i)] for i in rng.choice(len(paths), 12, replace=False)]
    with torch.no_grad():
        for path in pick:
            data = np.load(path)
            cropped = _crop(data["mel"], data["ids"], data["dur"], rng, max_frames=400)
            if cropped is None:
                continue
            loss, mel_loss, _ = _loss(model, _batch([cropped], device))
            losses.append(float(mel_loss))
    return float(np.mean(losses)) if losses else float("inf")


def os_cpu() -> int:
    import os
    return os.cpu_count() or 1


def _export_module(module, args, path: Path, names_in, names_out, axes) -> None:
    import torch

    path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = dict(
        input_names=names_in, output_names=names_out, dynamic_axes=axes,
        opset_version=17, do_constant_folding=True,
    )
    try:
        with torch.no_grad():
            torch.onnx.export(module, args, str(path), dynamo=False, **kwargs)
    except TypeError:
        with torch.no_grad():
            torch.onnx.export(module, args, str(path), **kwargs)


def export_acoustic() -> None:
    import torch

    # last.pt is the fully trained run. best.pt follows a noisy crop validation
    # score and can be an early, under-fit checkpoint.
    checkpoint = torch.load(OUT / "last.pt", map_location="cpu", weights_only=False)
    model = AcousticModel(len(PHONEMES), channels=checkpoint["channels"], blocks=checkpoint["blocks"])
    model.load_state_dict(checkpoint["model"])
    model.eval()

    class Encoder(torch.nn.Module):
        def __init__(self, acoustic):
            super().__init__()
            self.acoustic = acoustic

        def forward(self, ids):
            return self.acoustic.encode(ids)

    class Decoder(torch.nn.Module):
        def __init__(self, acoustic):
            super().__init__()
            self.acoustic = acoustic

        def forward(self, hidden):
            return self.acoustic.decode(hidden)

    VOICE.mkdir(parents=True, exist_ok=True)
    _export_module(
        Encoder(model).eval(), torch.zeros(1, 8, dtype=torch.long), VOICE / "encoder.onnx",
        ["ids"], ["hidden", "log_duration"],
        {"ids": {1: "phones"}, "hidden": {1: "phones"}, "log_duration": {1: "phones"}},
    )
    _export_module(
        Decoder(model).eval(), torch.zeros(1, 16, model.channels), VOICE / "decoder.onnx",
        ["hidden"], ["mel"],
        {"hidden": {1: "frames"}, "mel": {1: "frames"}},
    )
    from diin.voice.local import onnx_parameter_count

    acoustic = onnx_parameter_count(VOICE / "encoder.onnx") + onnx_parameter_count(VOICE / "decoder.onnx")
    vocoder_path = VOICE / "vocoder.onnx"
    vocoder_count = onnx_parameter_count(vocoder_path) if vocoder_path.is_file() else 0
    config = {
        "phonemes": list(PHONEMES),
        "channels": model.channels,
        "blocks": checkpoint["blocks"],
        "n_mel": N_MEL,
        "sample_rate_model": SAMPLE_RATE,
        "sample_rate_wav": 24000,
        "hop_length": 256,
        "length_scale": 1.0,
        "vocoder": "microsoft/speecht5_hifigan" if vocoder_count else "griffin-lim",
        "acoustic_parameters": acoustic,
        "vocoder_parameters": vocoder_count,
        "parameter_count": acoustic + vocoder_count,
    }
    (VOICE / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(json.dumps(config, indent=2), flush=True)


def export_vocoder() -> None:
    import torch
    from transformers import SpeechT5HifiGan

    vocoder = SpeechT5HifiGan.from_pretrained("microsoft/speecht5_hifigan").eval()
    VOICE.mkdir(parents=True, exist_ok=True)
    _export_module(
        vocoder, torch.zeros(1, 8, 80), VOICE / "vocoder.onnx",
        ["spectrogram"], ["waveform"],
        {"spectrogram": {1: "frames"}, "waveform": {1: "samples"}},
    )
    if (VOICE / "config.json").is_file():
        export_acoustic()


def _cpu_name() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def synthesize_samples() -> None:
    from diin.voice.local import LocalVoice, clear_voice_cache

    clear_voice_cache()
    voice = LocalVoice(VOICE)
    dest = ROOT / "samples" / "local-tts"
    dest.mkdir(parents=True, exist_ok=True)
    sentences = {
        "kumusta": "Kumusta ka na?",
        "umaga": "Magandang umaga po.",
        "bukas": "Bukas na tayo umalis.",
        "pito": "Pito ang anak nila.",
        "pito-stress": "Pitó ang anak nila.",
        "buhay": "Ang buhay ay mahalaga.",
    }
    for name, text in sentences.items():
        wav = voice.speak(text)
        (dest / f"{name}.wav").write_bytes(wav)
        print(name, len(wav), flush=True)


def evaluate() -> None:
    import statistics
    import wave

    from diin.voice.local import LocalVoice, clear_voice_cache, onnx_parameter_count

    clear_voice_cache()
    voice = LocalVoice(VOICE)
    text = "Magandang umaga po. Kumusta ka na?"
    voice.speak("Kumusta.")
    times = []
    wav = b""
    for _ in range(5):
        started = time.perf_counter()
        wav = voice.speak(text)
        times.append(time.perf_counter() - started)
    with wave.open(io.BytesIO(wav)) as clip:
        duration = clip.getnframes() / clip.getframerate()
        rate = clip.getframerate()
        channels = clip.getnchannels()
        width = clip.getsampwidth()
    files = {
        "encoder_bytes": (VOICE / "encoder.onnx").stat().st_size,
        "decoder_bytes": (VOICE / "decoder.onnx").stat().st_size,
    }
    if (VOICE / "vocoder.onnx").is_file():
        files["vocoder_bytes"] = (VOICE / "vocoder.onnx").stat().st_size
    pito = (ROOT / "samples" / "local-tts" / "pito.wav").read_bytes()
    stressed = (ROOT / "samples" / "local-tts" / "pito-stress.wav").read_bytes()
    prepared = {}
    trained = {}
    if (OUT / "prepare_stats.json").is_file():
        prepared = json.loads((OUT / "prepare_stats.json").read_text())
    if (OUT / "train_stats.json").is_file():
        trained = json.loads((OUT / "train_stats.json").read_text())
    record = {
        "prepared": prepared,
        "train": trained,
        "cpu": _cpu_name(),
        "cores": os_cpu(),
        "gpu": None,
    }
    record.update({
        "measured_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wav": {"rate": rate, "channels": channels, "sample_width_bytes": width, "seconds": duration},
        "rtf": {
            "text": text,
            "median_seconds": statistics.median(times),
            "audio_seconds": duration,
            "median_rtf": statistics.median(times) / duration,
            "runs": times,
        },
        "files": files,
        "parameter_count": onnx_parameter_count(VOICE / "encoder.onnx")
        + onnx_parameter_count(VOICE / "decoder.onnx")
        + (onnx_parameter_count(VOICE / "vocoder.onnx") if (VOICE / "vocoder.onnx").is_file() else 0),
        "stress_pair_pcm_identical": pito == stressed,
        "boses_comparison": None,
        "boses_comparison_reason": "SAPIN_API_KEY is not set on this machine.",
        "cer": _cer(voice),
    })
    (VOICE / "training_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2), flush=True)


def _load_16k(path: Path) -> np.ndarray:
    import wave

    with wave.open(str(path)) as clip:
        rate = clip.getframerate()
        pcm = np.frombuffer(clip.readframes(clip.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if rate == 16000:
        return pcm
    n_out = int(round(len(pcm) * 16000 / rate))
    source = np.linspace(0.0, 1.0, len(pcm), endpoint=False)
    target = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(target, source, pcm).astype(np.float32)


def _cer(voice) -> dict | None:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    # tiny is a weak Tagalog listener. small int8 is the model actually used here.
    model = WhisperModel("small", device="cpu", compute_type="int8")
    rows = []
    for name in ("kumusta", "umaga", "bukas", "pito", "buhay"):
        path = ROOT / "samples" / "local-tts" / f"{name}.wav"
        text = {
            "kumusta": "kumusta ka na",
            "umaga": "magandang umaga po",
            "bukas": "bukas na tayo umalis",
            "pito": "pito ang anak nila",
            "buhay": "ang buhay ay mahalaga",
        }[name]
        segments, _ = model.transcribe(_load_16k(path), language="tl", vad_filter=False)
        heard = " ".join(segment.text for segment in segments)
        rows.append({"name": name, "reference": text, "hypothesis": heard.strip().lower(),
                     "cer": _character_error(text, heard)})
    return {"asr": "faster-whisper small int8", "language": "tl", "sentences": rows,
            "mean_cer": float(np.mean([row["cer"] for row in rows]))}


def _character_error(reference: str, hypothesis: str) -> float:
    ref = [char for char in reference.lower() if char.isalnum() or char == " "]
    hyp = [char for char in hypothesis.lower() if char.isalnum() or char == " "]
    if not ref:
        return 1.0
    previous = list(range(len(hyp) + 1))
    for i, left in enumerate(ref, start=1):
        current = [i]
        for j, right in enumerate(hyp, start=1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (left != right),
            ))
        previous = current
    return previous[-1] / len(ref)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--rounds", type=int, default=0,
                      help="Extra EM alignment rounds. 0 keeps proportional durations.")
    fit = commands.add_parser("train")
    fit.add_argument("--steps", type=int, default=8000)
    fit.add_argument("--batch-size", type=int, default=8)
    fit.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    commands.add_parser("export")
    commands.add_parser("export-vocoder")
    commands.add_parser("samples")
    commands.add_parser("eval")
    everything = commands.add_parser("all")
    everything.add_argument("--steps", type=int, default=8000)
    everything.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.rounds)
    elif args.command == "train":
        train(args.steps, args.batch_size, args.device)
    elif args.command == "export":
        export_acoustic()
    elif args.command == "export-vocoder":
        export_vocoder()
    elif args.command == "samples":
        synthesize_samples()
    elif args.command == "eval":
        evaluate()
    elif args.command == "all":
        prepare(0)
        train(args.steps, 8, args.device)
        export_acoustic()
        synthesize_samples()
        evaluate()


if __name__ == "__main__":
    main()
