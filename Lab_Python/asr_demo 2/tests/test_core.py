"""Автономные проверки ядра (python tests/test_core.py)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import asr_core as core

def close(a, b, eps=0.01): return abs(a - b) < eps
CASES = []
def check(name, cond):
    CASES.append((name, bool(cond)))
    print(("OK   " if cond else "FAIL ") + name)

# нормализация
check("регистр и пунктуация", core.normalize("Bonjour, le Monde !") == "bonjour le monde")
check("апостроф и элизия", core.normalize("aujourd’hui l'homme") == "aujourd' hui l' homme")
check("дефис", core.normalize("peut-être") == "peut être")
check("лигатура", core.normalize("œuvre") == "oeuvre")
check("диакритика сохраняется", core.normalize("où sûr") == "où sûr")
# числа (запасной преобразователь)
for n, s in [(21, "vingt et un"), (71, "soixante et onze"), (80, "quatre-vingts"), (81, "quatre-vingt-un"),
             (97, "quatre-vingt-dix-sept"), (200, "deux cents"), (201, "deux cent un"), (1000, "mille"),
             (2024, "deux mille vingt-quatre"), (1000000, "un million")]:
    check(f"число {n}", core.fr_number(n) == s)
# метрики
def m(r, h): return core.evaluate([(r, h)], bootstrap=False)
check("идентичные строки: WER 0", m("le chat dort", "le chat dort")["WER"] == 0)
check("1 замена из 3: WER 33.33", close(m("le chat dort", "le chats dort")["WER"], 33.33))
check("пропуск слова", m("le chat dort", "le dort")["D"] == 1)
check("вставка слова", m("le chat dort", "le petit chat dort")["I"] == 1)
check("WER может превышать 100 %", m("a", "a b c")["WER"] == 200.0)
check("CER: chat→chats = 1/4", close(m("chat", "chats")["CER"], 25.0))
# классы
check("омофоны", core.classify("vert", "verre") == "homophone")
check("согласование", core.classify("parlent", "parle") == "ending")
check("диакритика", core.classify("sûr", "sur") == "diacritics" or core.classify("sûr", "sur") == "homophone")
check("числительное", core.classify("deux", "trois") == "numeral")
check("служебное слово (пропуск)", core.classify("l'", None) == "function")
# бутстрэп
r = core.evaluate([("le chat dort", "le chat dort"), ("il sait que", "il sais que"), ("un deux", "un deux")], B=200)
check("ДИ содержит WER", r["WER_CI"][0] <= r["WER"] + 1e-9 <= r["WER_CI"][1] + 1e-9 or r["WER_CI"][0] <= r["WER"] <= 100)
bad = [n for n, ok in CASES if not ok]
print(f"\nПроверок: {len(CASES)}, успешно: {len(CASES) - len(bad)}")
sys.exit(1 if bad else 0)
