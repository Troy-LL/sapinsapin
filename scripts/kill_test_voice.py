"""Kill test 2 clips: same SpeechT5 voice reads plain text vs Diin respelling.

Usage:
    pip install torch torchaudio transformers sentencepiece soundfile numpy speechbrain
    python scripts/kill_test_voice.py [--out scratch/kill_test_voice] [--xvector path.npy]
        [--tts models/speecht5_tts-fsc] [--vocoder models/speecht5_hifigan]

First run streams a few FSC read clips to build the speaker x-vector and caches it
under <out>/.cache (copy that file by USB to skip the download). Writes one wav per
(pair, variant) plus index.tsv. See docs/eval.md (kill test 2).
"""

import argparse
import io
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from speechbrain.inference.speaker import EncoderClassifier
from transformers import SpeechT5ForTextToSpeech, SpeechT5HifiGan, SpeechT5Tokenizer

TTS_REPO = "sapinsapin/speecht5_tts-fsc"
VOCODER_REPO = "microsoft/speecht5_hifigan"
XVECTOR_MODEL = "speechbrain/spkrec-xvect-voxceleb"
FSC_ROWS = "https://datasets-server.huggingface.co/rows?dataset=sapinsapin/filipinospeechcorpus&config=default&split=test"
SAMPLE_RATE = 16000
# halohalo serving default; these checkpoints do not predict their stop token reliably.
MAXLENRATIO = 12.0

PAIRS = [
    ("pito_seven", "Pito ang anak nila.", "pi-TO ang anak nila."),
    ("buhay_alive", "Buhay pa ang lola ko.", "bu-HAY pa ang lola ko."),
    ("aso_smoke", "Maraming aso sa kusina.", "Maraming a-SO sa kusina."),
    ("puno_full", "Puno na ang bus.", "pu-NO na ang bus."),
    ("baka_maybe", "Baka umulan mamaya.", "ba-KA umulan mamaya."),
]


def caps_only(respelled: str) -> str:
    return " ".join(w.replace("-", "") if any(c.isupper() for c in w[1:]) else w for w in respelled.split())


def fsc_mean_xvector(cache: Path, clips: int = 16) -> np.ndarray:
    """Mean x-vector of FSC read clips, the conditioning halohalo used for the model card samples."""
    encoder = EncoderClassifier.from_hparams(source=XVECTOR_MODEL, savedir=str(cache / "spkrec-xvect"))
    embeddings = []
    for offset in range(0, 3000, 100):
        rows = json.load(urllib.request.urlopen(f"{FSC_ROWS}&offset={offset}&length=100", timeout=60))["rows"]
        for row in (r["row"] for r in rows):
            if row["speech_type"] == "read" and 1.5 <= row["duration"] <= 10 and row["num_words"] >= 3:
                audio, _ = sf.read(io.BytesIO(urllib.request.urlopen(row["audio"][0]["src"], timeout=60).read()))
                emb = encoder.encode_batch(torch.tensor(audio, dtype=torch.float32).unsqueeze(0))
                embeddings.append(torch.nn.functional.normalize(emb, dim=2).squeeze())
                if len(embeddings) == clips:
                    return torch.stack(embeddings).mean(0).numpy().astype(np.float32)
    raise RuntimeError(f"found only {len(embeddings)} FSC read clips")


def load_xvector(path: str | None, cache: Path) -> torch.Tensor:
    if path is None:
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / "fsc_mean_xvector.npy"
        if not path.exists():
            np.save(path, fsc_mean_xvector(cache))
    return torch.tensor(np.load(path), dtype=torch.float32).unsqueeze(0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="scratch/kill_test_voice")
    parser.add_argument("--xvector", help="512-dim speaker x-vector .npy (default: FSC mean, built on first run)")
    parser.add_argument("--tts", default=TTS_REPO, help="hub id or local folder")
    parser.add_argument("--vocoder", default=VOCODER_REPO, help="hub id or local folder")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tokenizer = SpeechT5Tokenizer.from_pretrained(args.tts)
    model = SpeechT5ForTextToSpeech.from_pretrained(args.tts).eval()
    vocoder = SpeechT5HifiGan.from_pretrained(args.vocoder).eval()
    speaker = load_xvector(args.xvector, out / ".cache")

    rows = ["file\tvariant\ttext\tseconds_audio\tseconds_compute"]
    for name, plain, respelled in PAIRS:
        for variant, text in (("default", plain), ("diin_hyphen_caps", respelled), ("diin_caps", caps_only(respelled))):
            ids = tokenizer(text, return_tensors="pt")["input_ids"]
            if tokenizer.unk_token_id in ids:
                raise ValueError(f"tokenizer drops characters in {text!r}; strip tuldik first")
            start = time.perf_counter()
            with torch.no_grad():
                wav = model.generate_speech(ids, speaker, vocoder=vocoder, maxlenratio=MAXLENRATIO).numpy()
            took = time.perf_counter() - start
            file = f"{name}__{variant}.wav"
            sf.write(out / file, wav, SAMPLE_RATE)
            rows.append(f"{file}\t{variant}\t{text}\t{len(wav) / SAMPLE_RATE:.2f}\t{took:.2f}")
            print(rows[-1])
    (out / "index.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"wrote {len(rows) - 1} clips to {out}")


if __name__ == "__main__":
    main()
