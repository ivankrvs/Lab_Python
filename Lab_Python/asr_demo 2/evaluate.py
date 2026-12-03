"""evaluate.py – пакетная оценка моделей на корпусе из командной строки.

Примеры:
  python evaluate.py --source cv --path D:/cv-fr --n 200 --models small xlsr sb
  python evaluate.py --source fleurs --n 100 --models small medium large-v3
  python evaluate.py --source folder --path my_audio --models small --snr 10
"""
import argparse
import csv
import json
import os
import time

import asr_core as core
import data
import models


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["cv", "fleurs", "folder"], required=True)
    ap.add_argument("--path", default="")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--models", nargs="+", default=["small"], choices=list(models.SHORT))
    ap.add_argument("--snr", type=float, default=None, help="добавить белый шум с таким SNR, дБ")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    print(f"Загрузка данных: {a.source} …")
    items = data.load(a.source, a.path, a.n)
    print(f"Получено высказываний: {len(items)}; устройство: {models.device()}")
    results, utter = {}, []
    for short in a.models:
        name = models.SHORT[short]
        print(f"\n== {name} ==")
        m = models.get_model(name)
        pairs, t_proc, t_audio = [], 0.0, 0.0
        for k, (wav, ref, uid) in enumerate(items, 1):
            if a.snr is not None:
                wav = data.add_noise(wav, a.snr)
            t0 = time.perf_counter()
            hyp = models.transcribe(m, wav)
            t_proc += time.perf_counter() - t0
            t_audio += len(wav) / data.SR
            pairs.append((core.normalize(ref), core.normalize(hyp)))
            utter.append([name, uid, ref, hyp, pairs[-1][0], pairs[-1][1]])
            if k % 10 == 0 or k == len(items):
                print(f"  {k}/{len(items)}", end="\r")
        r = core.evaluate(pairs)
        r["RTF"] = t_proc / t_audio
        try:
            import torch
            r["GPU_GB"] = torch.cuda.max_memory_allocated() / 2 ** 30 if torch.cuda.is_available() else None
        except Exception:
            r["GPU_GB"] = None
        results[name] = r
        print(f"\n  WER {r['WER']:.2f} % [{r['WER_CI'][0]:.2f}; {r['WER_CI'][1]:.2f}]  CER {r['CER']:.2f} %  "
              f"K {r['K']:.2f}  RTF {r['RTF']:.3f}")
    with open(os.path.join(a.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump({"args": vars(a), "results": results}, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "utterances.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "id", "reference", "hypothesis", "ref_norm", "hyp_norm"])
        w.writerows(utter)
    with open(os.path.join(a.out, "summary.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "utterances", "WER", "WER_lo", "WER_hi", "CER", "K", "RTF"] + list(core.CLASS_NAMES))
        for name, r in results.items():
            w.writerow([name, r["N_utt"], f"{r['WER']:.2f}", f"{r['WER_CI'][0]:.2f}", f"{r['WER_CI'][1]:.2f}",
                        f"{r['CER']:.2f}", f"{r['K']:.2f}", f"{r['RTF']:.3f}"] + [r["classes"].get(c, 0) for c in core.CLASS_NAMES])
    print(f"\nГотово. Файлы: {a.out}/summary.csv, results.json, utterances.csv")


if __name__ == "__main__":
    main()
