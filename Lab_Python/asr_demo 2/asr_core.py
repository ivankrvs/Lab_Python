"""asr_core.py – ядро программы: нормализация текста, метрики качества, классификация ошибок.

Модуль не зависит от нейросетевых библиотек (нужен только numpy), поэтому его можно
проверить и продемонстрировать без установки torch/transformers: python demo_offline.py
"""
import re
import unicodedata
from collections import Counter

import numpy as np

# ----------------------------------------------------------------------------- числа
_UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
          "onze", "douze", "treize", "quatorze", "quinze", "seize"]
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below100(n, final=True):
    if n < 17:
        return _UNITS[n]
    if n < 20:
        return "dix-" + _UNITS[n - 10]
    if n < 70:
        t, u = divmod(n, 10)
        if u == 0:
            return _TENS[t]
        return _TENS[t] + (" et un" if u == 1 else "-" + _UNITS[u])
    if n < 80:
        r = n - 60
        return "soixante et onze" if r == 11 else "soixante-" + _below100(r)
    r = n - 80
    if r == 0:
        return "quatre-vingts" if final else "quatre-vingt"
    return "quatre-vingt-" + _below100(r)


def _below1000(n, final=True):
    h, r = divmod(n, 100)
    if h == 0:
        return _below100(r, final)
    s = "cent" if h == 1 else _UNITS[h] + " cent"
    if r == 0:
        return s + ("s" if h > 1 and final else "")
    return s + " " + _below100(r, final)


def fr_number(n):
    """Целое число прописью по-французски (запасной вариант, если нет пакета num2words)."""
    if n < 1000:
        return _below1000(n)
    out = []
    for unit, name in ((10 ** 9, "milliard"), (10 ** 6, "million")):
        if n >= unit:
            q, n = divmod(n, unit)
            out.append(f"{fr_number(q)} {name}" + ("s" if q > 1 else ""))
    if n >= 1000:
        q, n = divmod(n, 1000)
        out.append("mille" if q == 1 else _below1000(q, final=False) + " mille")
    if n:
        out.append(_below1000(n))
    return " ".join(out)


try:  # если пакет установлен, используем его
    from num2words import num2words as _n2w

    def _num(n):
        return _n2w(n, lang="fr")
except Exception:  # pragma: no cover
    _num = fr_number


# ----------------------------------------------------------------------------- нормализация
def normalize(text):
    """Единая нормализация эталонов и гипотез (таблица 3.4 пояснительной записки)."""
    t = unicodedata.normalize("NFC", text or "").lower()
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'").replace("œ", "oe").replace("æ", "ae")
    t = re.sub(r"\b\d+\b", lambda m: _num(int(m.group())), t)
    t = re.sub(r"[^\w\s']", " ", t.replace("-", " ")).replace("_", " ")
    t = re.sub(r"'\s*", "' ", t)
    return re.sub(r"\s+", " ", t).strip()


# ----------------------------------------------------------------------------- выравнивание
def align(ref, hyp):
    """Выравнивание по Левенштейну. Возвращает список (операция, слово_эталона, слово_гипотезы);
    операции: equal, sub, del, ins."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        d[i][0] = i
    for j in range(1, m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            c = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            ops.append(("equal" if ref[i - 1] == hyp[j - 1] else "sub", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append(("del", ref[i - 1], None))
            i -= 1
        else:
            ops.append(("ins", None, hyp[j - 1]))
            j -= 1
    return ops[::-1]


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


# ----------------------------------------------------------------------------- классы ошибок
HOMO = [set(s.split()) for s in [
    "ver vert verre vers vair", "saint sein sain ceint", "sait sais", "ces ses", "ce se", "est et", "a à",
    "ou où", "la là", "sur sûr", "du dû", "mais mes met", "peu peut peux", "son sont", "on ont", "leur leurs",
    "cent sans sang", "mer mère maire", "pain pin peint", "vin vingt", "chant champ", "tant temps",
    "cou coup coût", "foi fois foie", "voix voie", "ça sa", "lait laid", "près prêt", "quand quant"]]
NUMS = set("zéro un une deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize "
           "vingt trente quarante cinquante soixante cent cents mille million millions milliard".split())
FUNC = set("le la les l' un une des du de d' à au aux et en y ne n' se s' ce c' que qu' qui je j' tu il elle on "
           "nous vous ils elles me m' te t' lui leur dans par pour sur avec est a ont sont".split())
CLASS_NAMES = {"homophone": "омофоны", "ending": "окончания", "diacritics": "диакритика",
               "numeral": "числительные", "function": "служебные слова", "other": "прочие"}


def strip_acc(w):
    return "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")


def classify(a, b):
    """Класс ошибки для пары (слово эталона, слово гипотезы); None означает пропуск/вставку."""
    if a is None or b is None:
        return "function" if (a or b) in FUNC else "other"
    if any(a in s and b in s for s in HOMO):
        return "homophone"
    if strip_acc(a) == strip_acc(b):
        return "diacritics"
    if a in NUMS or b in NUMS:
        return "numeral"
    k = min(len(a), len(b))
    if k >= 3 and a[:k - 2] == b[:k - 2] and abs(len(a) - len(b)) <= 2:
        return "ending"
    return "other"


def error_table(ref, hyp):
    """Таблица ошибок одной пары: (эталон, гипотеза, тип операции, класс)."""
    rows = []
    for op, a, b in align(ref.split(), hyp.split()):
        if op == "equal":
            continue
        rows.append([a or "—", b or "—", {"sub": "замена", "del": "пропуск", "ins": "вставка"}[op],
                     CLASS_NAMES[classify(a, b)]])
    return rows


def diff_tokens(ref, hyp):
    """Список (текст, метка) для подсветки различий в интерфейсе."""
    out = []
    for op, a, b in align(ref.split(), hyp.split()):
        if op == "equal":
            out.append((a + " ", None))
        elif op == "sub":
            out.append((f"{b} (эталон: {a}) ", "замена"))
        elif op == "ins":
            out.append((b + " ", "вставка"))
        else:
            out.append((f"[{a}] ", "пропуск"))
    return out


# ----------------------------------------------------------------------------- метрики
def bootstrap_ci(err, n, B=1000, seed=0):
    """95 %-й доверительный интервал WER (в %) бутстрэпом по высказываниям."""
    err, n = np.asarray(err), np.asarray(n)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(err), size=(B, len(err)))
    w = 100.0 * err[idx].sum(axis=1) / n[idx].sum(axis=1)
    return [float(np.percentile(w, 2.5)), float(np.percentile(w, 97.5))]


def evaluate(pairs, bootstrap=True, B=1000):
    """pairs – список (эталон, гипотеза) после нормализации. Возвращает словарь метрик."""
    pairs = [(r, h) for r, h in pairs if r.strip()]
    if not pairs:
        raise ValueError("нет непустых эталонов")
    S = D = I = N = 0
    ch_err = ch_len = 0
    err_u, n_u = [], []
    classes = Counter()
    for r, h in pairs:
        ops = align(r.split(), h.split())
        c = Counter(o[0] for o in ops)
        S, D, I = S + c["sub"], D + c["del"], I + c["ins"]
        nw = len(r.split())
        N += nw
        err_u.append(c["sub"] + c["del"] + c["ins"])
        n_u.append(nw)
        ch_err += edit_distance(r, h)
        ch_len += len(r)
        for op, a, b in ops:
            if op != "equal":
                classes[classify(a, b)] += 1
    res = {"N_utt": len(pairs), "N": N, "S": S, "D": D, "I": I,
           "WER": 100.0 * (S + D + I) / N, "CER": 100.0 * ch_err / ch_len, "classes": dict(classes)}
    res["K"] = res["WER"] / res["CER"] if res["CER"] > 0 else None
    if bootstrap and len(pairs) > 1:
        res["WER_CI"] = bootstrap_ci(err_u, n_u, B)
    else:
        res["WER_CI"] = [res["WER"], res["WER"]]
    return res
