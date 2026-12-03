"""demo_offline.py – демонстрация ядра программы БЕЗ нейросетей и без установки тяжёлых библиотек.
Показывает нормализацию, подсчёт WER/CER, классификацию ошибок и доверительный интервал на примерах.
Запуск: python demo_offline.py"""
import asr_core as core

SAMPLES = [  # (эталон, «гипотеза системы»)
    ("Il sait que c’est vrai.", "il sais que c'est vrai"),
    ("Les lettres qu’il a écrites sont arrivées.", "Les lettres qu'il a écrit sont arrivé."),
    ("Elle a 21 ans et habite où ?", "elle a vingt et un ans et habite ou"),
    ("Le ver vert va vers le verre.", "le verre vert va vers le ver"),
    ("Aujourd’hui, il fait beau.", "aujourd'hui il fait beau"),
    ("Quatre-vingt-dix-sept personnes sont venues.", "quatre vingt dix sept personnes sont venu"),
]

if __name__ == "__main__":
    pairs = []
    for ref, hyp in SAMPLES:
        r, h = core.normalize(ref), core.normalize(hyp)
        pairs.append((r, h))
        res = core.evaluate([(r, h)], bootstrap=False)
        print(f"эталон : {ref}\nгипотеза: {hyp}\nнорм.   : {r} | {h}")
        print(f"WER {res['WER']:.1f} %  CER {res['CER']:.1f} %  ошибки: {core.error_table(r, h)}\n")
    tot = core.evaluate(pairs)
    print("ИТОГО: WER %.2f %% [%.2f; %.2f]  CER %.2f %%  K=%.2f" % (tot["WER"], *tot["WER_CI"], tot["CER"], tot["K"]))
    print("Классы ошибок:", {core.CLASS_NAMES[k]: v for k, v in tot["classes"].items()})
