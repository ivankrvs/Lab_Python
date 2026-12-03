"""data.py – загрузка аудио и корпусов: Common Voice (папка), FLEURS (Hugging Face), своя папка."""
import csv
import os
import random

import numpy as np

SR = 16000
AUDIO_EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a")


def load_audio(path):
    import librosa
    wav, _ = librosa.load(path, sr=SR, mono=True)
    return wav.astype(np.float32)


def load_cv(path, n, seed=42, max_sec=30):
    """Common Voice: папка с файлом test.tsv и подпапкой clips/. Пропускает клипы, которых нет на диске."""
    with open(os.path.join(path, "test.tsv"), encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    random.Random(seed).shuffle(rows)
    out = []
    for r in rows:
        if len(out) >= n:
            break
        p = os.path.join(path, "clips", r["path"])
        if not os.path.exists(p):
            continue
        wav = load_audio(p)
        if len(wav) / SR <= max_sec:
            out.append((wav, r["sentence"], r["path"]))
    return out


def load_fleurs(n, split="test"):
    """FLEURS fr_fr через Hugging Face datasets (нужен datasets<4)."""
    from datasets import load_dataset
    ds = load_dataset("google/fleurs", "fr_fr", split=split, trust_remote_code=True)
    out = []
    for ex in ds:
        if len(out) >= n:
            break
        out.append((np.asarray(ex["audio"]["array"], dtype=np.float32), ex["raw_transcription"], str(ex["id"])))
    return out


def load_folder(path, n):
    """Своя папка: файл name.wav/mp3 и рядом name.txt с эталонным текстом."""
    out = []
    for fn in sorted(os.listdir(path)):
        base, ext = os.path.splitext(fn)
        txt = os.path.join(path, base + ".txt")
        if ext.lower() in AUDIO_EXT and os.path.exists(txt):
            with open(txt, encoding="utf-8") as f:
                out.append((load_audio(os.path.join(path, fn)), f.read().strip(), fn))
        if len(out) >= n:
            break
    return out


def load(source, path, n):
    if source == "cv":
        return load_cv(path, n)
    if source == "fleurs":
        return load_fleurs(n)
    if source == "folder":
        return load_folder(path, n)
    raise ValueError(source)


def add_noise(wav, snr_db, seed=0):
    """Белый гауссов шум с заданным SNR (формула 1.7)."""
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(len(wav))
    noise *= np.sqrt(np.mean(wav.astype(np.float64) ** 2) / (10 ** (snr_db / 10)) / np.mean(noise ** 2))
    return (wav + noise).astype(np.float32)
