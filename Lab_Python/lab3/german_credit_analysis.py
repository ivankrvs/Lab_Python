#!/usr/bin/env python3
"""Лабораторная работа 3. Анализ набора данных «German Credit Data» (UCI, Statlog).

Скрипт выполняет весь конвейер работы:

    1. загрузка данных (скачивание с UCI либо локальный файл) и именование столбцов;
    2. подготовка: проверка пропусков, типов, диапазонов, дубликатов;
    3. кодирование категориальных признаков (label encoding и one-hot);
    4. описательная статистика, частоты, корреляции, группировки и агрегации;
    5. визуализация (гистограммы, boxplot, тепловая карта, барплоты, scatter);
    6. работа с SQLite: создание таблиц, вставка данных, разнообразные SQL-запросы;
    7. дополнительно: ранжирование признаков (V Крамера, взаимная информация)
       и случайный лес для оценки значимости признаков;
    8. формирование отчёта Word (модуль report_builder.py, нужен python-docx).

Запуск:
    python german_credit_analysis.py
    python german_credit_analysis.py --data data/german.data --author "Иванов Иван Иванович" --group "5"

Используются только pandas, numpy, matplotlib, seaborn, scikit-learn и sqlite3
(отчёт Word формируется дополнительным модулем и не влияет на анализ).
"""

from __future__ import annotations

import argparse
import io
import sqlite3
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib

matplotlib.use("Agg")  # рисуем в файлы, окно не нужно (работает и без дисплея)
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.feature_selection import mutual_info_classif  # noqa: E402
from sklearn.model_selection import StratifiedKFold, cross_val_score  # noqa: E402
from sklearn.preprocessing import OrdinalEncoder  # noqa: E402

RANDOM_STATE = 42
BASE_DIR = Path(__file__).resolve().parent

# --------------------------------------------------------------------------- #
# 1. Спецификация набора данных (german.doc)                                   #
# --------------------------------------------------------------------------- #

# Именованные столбцы в порядке следования в файле german.data (20 признаков + цель).
COLUMNS: List[str] = [
    "checking_status",        # 1  состояние текущего счёта (кат.)
    "duration_months",        # 2  срок кредита, мес. (числ.)
    "credit_history",         # 3  кредитная история (кат.)
    "purpose",                # 4  цель кредита (кат.)
    "credit_amount",          # 5  сумма кредита, DM (числ.)
    "savings",                # 6  сбережения / облигации (кат.)
    "employment_since",       # 7  стаж на текущем месте (кат.)
    "installment_rate",       # 8  взнос в % от располагаемого дохода (числ.)
    "personal_status",        # 9  пол и семейное положение (кат.)
    "other_debtors",          # 10 другие должники / поручители (кат.)
    "residence_since",        # 11 проживание по текущему адресу, лет (числ.)
    "property",               # 12 имущество (кат.)
    "age",                    # 13 возраст, лет (числ.)
    "other_installment_plans",  # 14 другие рассрочки (кат.)
    "housing",                # 15 жильё (кат.)
    "existing_credits",       # 16 число кредитов в этом банке (числ.)
    "job",                    # 17 профессия (кат.)
    "num_dependents",         # 18 число иждивенцев (числ.)
    "telephone",              # 19 телефон (кат.)
    "foreign_worker",         # 20 иностранный работник (кат.)
    "target",                 # 21 целевая переменная: 1 = хороший, 2 = плохой
]

NUMERIC: List[str] = [
    "duration_months", "credit_amount", "installment_rate", "residence_since",
    "age", "existing_credits", "num_dependents",
]
# Непрерывные признаки (для гистограмм) и дискретные с малым числом значений.
CONTINUOUS: List[str] = ["duration_months", "credit_amount", "age"]
DISCRETE: List[str] = ["installment_rate", "residence_since", "existing_credits", "num_dependents"]
CATEGORICAL: List[str] = [c for c in COLUMNS if c not in NUMERIC + ["target"]]

NUM_RU: Dict[str, str] = {
    "duration_months": "Срок кредита (мес.)",
    "credit_amount": "Сумма кредита (DM)",
    "installment_rate": "Взнос, % от дохода",
    "residence_since": "Проживание по адресу (лет)",
    "age": "Возраст (лет)",
    "existing_credits": "Кредитов в банке",
    "num_dependents": "Число иждивенцев",
    "is_bad": "Плохой кредит (1/0)",
}
FEATURE_RU: Dict[str, str] = {
    "checking_status": "Состояние текущего счёта",
    "credit_history": "Кредитная история",
    "purpose": "Цель кредита",
    "savings": "Сбережения",
    "employment_since": "Стаж работы",
    "personal_status": "Пол и семейное положение",
    "other_debtors": "Другие должники/поручители",
    "property": "Имущество",
    "other_installment_plans": "Другие рассрочки",
    "housing": "Жильё",
    "job": "Профессия",
    "telephone": "Телефон",
    "foreign_worker": "Иностранный работник",
    **NUM_RU,
}

# Расшифровка кодов категориальных признаков. Порядок ключей = порядок категорий
# (для порядковых признаков он соответствует возрастанию уровня).
CODE_LABELS: Dict[str, Dict[str, str]] = {
    "checking_status": {"A11": "< 0 DM", "A12": "0–200 DM", "A13": "≥ 200 DM", "A14": "нет счёта"},
    "credit_history": {
        "A30": "нет кредитов / все погашены", "A31": "все погашены в этом банке",
        "A32": "погашаются вовремя", "A33": "были просрочки", "A34": "критический счёт",
    },
    "purpose": {
        "A40": "новый автомобиль", "A41": "б/у автомобиль", "A42": "мебель",
        "A43": "радио/ТВ", "A44": "бытовая техника", "A45": "ремонт", "A46": "образование",
        "A47": "отпуск", "A48": "переподготовка", "A49": "бизнес", "A410": "прочее",
    },
    "savings": {
        "A61": "< 100 DM", "A62": "100–500 DM", "A63": "500–1000 DM",
        "A64": "≥ 1000 DM", "A65": "неизвестно / нет",
    },
    "employment_since": {
        "A71": "безработный", "A72": "< 1 года", "A73": "1–4 года", "A74": "4–7 лет", "A75": "≥ 7 лет",
    },
    "personal_status": {
        "A91": "муж., разведён", "A92": "жен., разведена/замужем", "A93": "муж., холост",
        "A94": "муж., женат/вдовец", "A95": "жен., не замужем",
    },
    "other_debtors": {"A101": "нет", "A102": "созаёмщик", "A103": "поручитель"},
    "property": {
        "A121": "недвижимость", "A122": "страховка / стройсберкасса",
        "A123": "автомобиль / прочее", "A124": "нет / неизвестно",
    },
    "other_installment_plans": {"A141": "банк", "A142": "магазины", "A143": "нет"},
    "housing": {"A151": "аренда", "A152": "собственное", "A153": "бесплатно"},
    "job": {
        "A171": "безработный / неквалиф. нерезидент", "A172": "неквалифицированный",
        "A173": "квалифицированный служащий", "A174": "руководитель / высококвалиф.",
    },
    "telephone": {"A191": "нет", "A192": "есть"},
    "foreign_worker": {"A201": "да", "A202": "нет"},
}
RISK_RU = {"good": "Хороший", "bad": "Плохой"}
RISK_COLORS = {"Хороший": "#4C9F70", "Плохой": "#D1495B"}

# Источники данных: сначала архив со страницы набора, затем «старый» прямой путь.
UCI_SOURCES: List[Tuple[str, str]] = [
    ("zip", "https://archive.ics.uci.edu/static/public/144/statlog+german+credit+data.zip"),
    ("raw", "https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.data"),
]


# --------------------------------------------------------------------------- #
# 2. Загрузка данных                                                           #
# --------------------------------------------------------------------------- #
def download_german_data(dest: Path) -> Path:
    """Скачать german.data с UCI и сохранить в ``dest``.

    :raises RuntimeError: если ни один из источников недоступен.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: List[str] = []
    for kind, url in UCI_SOURCES:
        try:
            print(f"  Скачивание: {url}")
            with urllib.request.urlopen(url, timeout=30) as response:
                payload = response.read()
            if kind == "zip":
                with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                    payload = archive.read("german.data")
            dest.write_bytes(payload)
            return dest
        except (urllib.error.URLError, OSError, KeyError, zipfile.BadZipFile) as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError(
        "Не удалось скачать набор данных:\n  " + "\n  ".join(errors)
        + f"\nСкачайте german.data вручную с https://archive.ics.uci.edu/dataset/144 "
        f"и положите его в {dest} (или укажите путь через --data)."
    )


def load_raw_data(path: Path) -> pd.DataFrame:
    """Прочитать german.data (значения разделены пробелами, заголовка нет)."""
    return pd.read_csv(
        path, sep=r"\s+", header=None, names=COLUMNS,
        dtype={col: str for col in CATEGORICAL}, encoding="utf-8",
    )


# --------------------------------------------------------------------------- #
# 3. Подготовка данных                                                         #
# --------------------------------------------------------------------------- #
def prepare_data(raw: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, object]]:
    """Проверить и подготовить данные.

    Возвращает очищенный DataFrame и словарь с отчётом о проверках.
    В исходном наборе явных пропусков нет, но функция обрабатывает их в общем виде:
    числовые значения заменяются медианой, категориальные - модой.
    «Скрытые» пропуски (категории «неизвестно / нет») сохраняются как отдельная
    информативная категория.
    """
    df = raw.copy()
    info: Dict[str, object] = {"raw_shape": raw.shape}

    # Нестандартные маркеры пропусков -> NaN
    df = df.replace({"?": np.nan, "NA": np.nan, "": np.nan})

    # Числовые признаки: приведение типа; нечисловое значение -> NaN
    for col in NUMERIC + ["target"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Журнал обработки пропусков
    missing = df.isna().sum()
    rows = []
    for col in COLUMNS:
        n_missing = int(missing[col])
        if n_missing == 0:
            action = "пропусков нет"
        elif col in NUMERIC:
            df[col] = df[col].fillna(df[col].median())
            action = "заполнено медианой"
        elif col in CATEGORICAL:
            df[col] = df[col].fillna(df[col].mode().iloc[0])
            action = "заполнено модой"
        else:
            df = df.dropna(subset=[col])
            action = "строки удалены (нет целевой переменной)"
        rows.append({"feature": col, "missing": n_missing, "action": action})
    info["missing_log"] = pd.DataFrame(rows)

    # Целые типы для числовых признаков (после заполнения медианой)
    for col in NUMERIC + ["target"]:
        df[col] = df[col].round().astype(int)

    # Проверки диапазонов и дубликатов
    info["bad_ranges"] = {
        "age вне 18..100": int((~df["age"].between(18, 100)).sum()),
        "duration_months <= 0": int((df["duration_months"] <= 0).sum()),
        "credit_amount <= 0": int((df["credit_amount"] <= 0).sum()),
        "installment_rate вне 1..4": int((~df["installment_rate"].between(1, 4)).sum()),
        "target не 1/2": int((~df["target"].isin([1, 2])).sum()),
    }
    info["duplicates"] = int(df.duplicated().sum())

    # Неизвестные коды категорий (не описанные в спецификации)
    unknown = {}
    for col in CATEGORICAL:
        bad = set(df[col].unique()) - set(CODE_LABELS[col])
        if bad:
            unknown[col] = sorted(bad)
    info["unknown_codes"] = unknown

    # «Скрытые» пропуски - смысловые категории «неизвестно / нет»
    hidden = {
        "checking_status = A14 (нет счёта)": int((df["checking_status"] == "A14").sum()),
        "savings = A65 (неизвестно / нет)": int((df["savings"] == "A65").sum()),
        "property = A124 (нет / неизвестно)": int((df["property"] == "A124").sum()),
    }
    info["hidden_unknown"] = hidden

    # Целевая переменная: 1 -> good, 2 -> bad; бинарный признак is_bad (1 = плохой)
    df.insert(0, "id", np.arange(1, len(df) + 1))
    df["credit_risk"] = df["target"].map({1: "good", 2: "bad"})
    df["is_bad"] = (df["target"] == 2).astype(int)
    df = df.drop(columns="target")
    df["credit_risk_ru"] = df["credit_risk"].map(RISK_RU)
    info["clean_shape"] = df.shape
    return df, info


# --------------------------------------------------------------------------- #
# 4. Кодирование категориальных признаков                                      #
# --------------------------------------------------------------------------- #
def encode_categorical(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Закодировать категориальные признаки двумя способами.

    * label encoding (OrdinalEncoder) - один числовой столбец ``<имя>_le`` на признак;
      порядок кодов задан порядком категорий в спецификации;
    * one-hot encoding (get_dummies) - бинарные столбцы ``<имя>_<код>``.

    Возвращает (df_label, df_onehot, таблицу соответствия кодов).
    """
    categories = [[c for c in CODE_LABELS[col] if c in set(df[col])] for col in CATEGORICAL]
    encoder = OrdinalEncoder(categories=categories, dtype=int)
    codes = encoder.fit_transform(df[CATEGORICAL])
    df_label = pd.DataFrame(codes, columns=[f"{c}_le" for c in CATEGORICAL], index=df.index)

    df_onehot = pd.get_dummies(df[CATEGORICAL], dtype=int)

    rows = []
    for col, cats in zip(CATEGORICAL, categories):
        for number, code in enumerate(cats):
            rows.append({
                "feature": col, "code": code, "label_encoding": number,
                "description": CODE_LABELS[col][code],
            })
    return df_label, df_onehot, pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# 5. Описательная статистика, корреляции, группировки                          #
# --------------------------------------------------------------------------- #
def iqr_outliers(series: pd.Series) -> int:
    """Число выбросов по правилу 1.5·IQR."""
    q1, q3 = series.quantile([0.25, 0.75])
    iqr = q3 - q1
    return int(((series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)).sum())


def describe_numeric(df: pd.DataFrame) -> pd.DataFrame:
    """Описательные статистики числовых признаков + асимметрия, эксцесс, выбросы."""
    desc = df[NUMERIC].describe().T
    desc["skew"] = df[NUMERIC].skew()
    desc["kurtosis"] = df[NUMERIC].kurt()
    desc["outliers_iqr"] = [iqr_outliers(df[c]) for c in NUMERIC]
    desc["count"] = desc["count"].astype(int)
    return desc


def category_frequencies(df: pd.DataFrame) -> pd.DataFrame:
    """Частоты категорий по всем категориальным признакам (длинная таблица)."""
    parts = []
    for col in CATEGORICAL:
        vc = df[col].value_counts().rename_axis("code").reset_index(name="count")
        vc.insert(0, "feature", col)
        vc["label"] = vc["code"].map(CODE_LABELS[col])
        vc["share_pct"] = (100 * vc["count"] / len(df)).round(1)
        bad = df.groupby(col)["is_bad"].mean().mul(100).round(1)
        vc["bad_pct"] = vc["code"].map(bad)
        parts.append(vc)
    return pd.concat(parts, ignore_index=True)


def cramers_v(x: pd.Series, y: pd.Series) -> float:
    """Коэффициент V Крамера (0..1) - сила связи двух категориальных переменных."""
    observed = pd.crosstab(x, y).to_numpy(dtype=float)
    expected = observed.sum(axis=1, keepdims=True) @ observed.sum(axis=0, keepdims=True) / observed.sum()
    chi2 = ((observed - expected) ** 2 / expected).sum()
    rows, cols = observed.shape
    return float(np.sqrt(chi2 / (observed.sum() * (min(rows, cols) - 1))))


def feature_ranking(df: pd.DataFrame, df_label: pd.DataFrame) -> pd.DataFrame:
    """Ранжирование признаков по связи с целевой переменной.

    * числовые: |коэффициент корреляции Пирсона| с is_bad (точечно-бисериальный);
    * категориальные: V Крамера;
    * для всех: взаимная информация (mutual_info_classif).
    """
    rows = []
    for col in NUMERIC:
        rows.append({"feature": col, "type": "числовой",
                     "association": abs(df[col].corr(df["is_bad"]))})
    for col in CATEGORICAL:
        rows.append({"feature": col, "type": "категориальный",
                     "association": cramers_v(df[col], df["is_bad"])})
    ranking = pd.DataFrame(rows)

    x = pd.concat([df[NUMERIC], df_label], axis=1)
    discrete_mask = [c not in CONTINUOUS for c in x.columns]
    mi = mutual_info_classif(x, df["is_bad"], discrete_features=discrete_mask, random_state=RANDOM_STATE)
    mi_map = dict(zip(x.columns, mi))
    ranking["mutual_info"] = [
        mi_map[c] if c in NUMERIC else mi_map[f"{c}_le"] for c in ranking["feature"]
    ]
    ranking["feature_ru"] = ranking["feature"].map(FEATURE_RU)
    return ranking.sort_values("association", ascending=False).reset_index(drop=True)


def random_forest_importance(df: pd.DataFrame, df_onehot: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, float]]:
    """Случайный лес: ROC AUC (5-fold CV) и важность признаков, агрегированная по исходным признакам."""
    x = pd.concat([df[NUMERIC], df_onehot], axis=1)
    y = df["is_bad"]
    model = RandomForestClassifier(
        n_estimators=300, min_samples_leaf=3, class_weight="balanced",
        random_state=RANDOM_STATE, n_jobs=-1,
    )
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    scores = cross_val_score(model, x, y, cv=cv, scoring="roc_auc")
    model.fit(x, y)
    importance = pd.Series(model.feature_importances_, index=x.columns)
    # Суммируем важности dummy-столбцов обратно по исходному признаку
    grouped: Dict[str, float] = {}
    for column, value in importance.items():
        original = column if column in NUMERIC else next(c for c in CATEGORICAL if column.startswith(c + "_"))
        grouped[original] = grouped.get(original, 0.0) + float(value)
    table = (pd.Series(grouped, name="importance").rename_axis("feature").reset_index()
             .sort_values("importance", ascending=False).reset_index(drop=True))
    table["feature_ru"] = table["feature"].map(FEATURE_RU)
    return table, {"auc_mean": float(scores.mean()), "auc_std": float(scores.std())}


def make_age_groups(df: pd.DataFrame) -> pd.Series:
    """Возрастные группы для группировок и графиков."""
    return pd.cut(df["age"], bins=[0, 25, 35, 45, 60, 200], right=False,
                  labels=["до 25", "25–34", "35–44", "45–59", "60+"])


def aggregations(df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Группировки и агрегации по ключевым признакам."""
    out: Dict[str, pd.DataFrame] = {}
    out["by_risk"] = (
        df.groupby("credit_risk_ru")[["duration_months", "credit_amount", "age", "installment_rate"]]
        .agg(["mean", "median", "std"]).round(2)
    )
    by_purpose = df.groupby("purpose").agg(
        clients=("id", "count"), avg_amount=("credit_amount", "mean"),
        avg_duration=("duration_months", "mean"), bad_pct=("is_bad", "mean"),
    )
    by_purpose["bad_pct"] = (by_purpose["bad_pct"] * 100).round(1)
    by_purpose[["avg_amount", "avg_duration"]] = by_purpose[["avg_amount", "avg_duration"]].round(1)
    by_purpose.insert(0, "label", [CODE_LABELS["purpose"][c] for c in by_purpose.index])
    out["by_purpose"] = by_purpose.sort_values("clients", ascending=False).reset_index()

    age_group = make_age_groups(df)
    by_age = df.groupby(age_group, observed=True).agg(
        clients=("id", "count"), avg_amount=("credit_amount", "mean"), bad_pct=("is_bad", "mean"),
    )
    by_age["bad_pct"] = (by_age["bad_pct"] * 100).round(1)
    by_age["avg_amount"] = by_age["avg_amount"].round(1)
    out["by_age"] = by_age.rename_axis("age_group").reset_index()

    # Сводная таблица: доля плохих кредитов по статусу счёта и истории
    pivot = df.pivot_table(index="checking_status", columns="credit_history",
                           values="is_bad", aggfunc="mean").mul(100).round(1)
    out["pivot_status_history"] = pivot
    return out


# --------------------------------------------------------------------------- #
# 6. Визуализация                                                              #
# --------------------------------------------------------------------------- #
def labelled(df: pd.DataFrame, col: str) -> pd.Categorical:
    """Столбец с русскими подписями категорий в порядке спецификации."""
    order = [CODE_LABELS[col][c] for c in CODE_LABELS[col] if c in set(df[col])]
    return pd.Categorical(df[col].map(CODE_LABELS[col]), categories=order, ordered=True)


def save_figure(fig: plt.Figure, path: Path) -> str:
    """Сохранить рисунок и закрыть его (освобождает память)."""
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path.name


def plot_all(df: pd.DataFrame, ranking: pd.DataFrame, rf_table: pd.DataFrame, fig_dir: Path) -> List[Dict[str, str]]:
    """Построить все графики. Возвращает список {file, key, title} для отчёта."""
    fig_dir.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", font="DejaVu Sans")
    figures: List[Dict[str, str]] = []

    def add(key: str, title: str, name: str, fig: plt.Figure) -> None:
        figures.append({"key": key, "title": title, "file": save_figure(fig, fig_dir / name)})

    # 1. Баланс классов (столбчатая диаграмма)
    fig, ax = plt.subplots(figsize=(5.5, 4))
    order = ["Хороший", "Плохой"]
    sns.countplot(data=df, x="credit_risk_ru", order=order, hue="credit_risk_ru",
                  palette=RISK_COLORS, legend=False, ax=ax)
    for patch in ax.patches:
        share = 100 * patch.get_height() / len(df)
        ax.annotate(f"{int(patch.get_height())} ({share:.1f}%)", (patch.get_x() + patch.get_width() / 2, patch.get_height()),
                    ha="center", va="bottom", fontsize=10)
    ax.set(xlabel="Статус кредита", ylabel="Число клиентов", title="Баланс классов целевой переменной")
    ax.margins(y=0.12)
    add("balance", "Баланс классов", "01_class_balance.png", fig)

    # 2. Гистограммы непрерывных признаков + KDE + медиана
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    for ax, col in zip(axes, CONTINUOUS):
        sns.histplot(df[col], bins=30, kde=True, color="#3E6FB0", ax=ax)
        ax.axvline(df[col].median(), color="#D1495B", linestyle="--", label=f"медиана = {df[col].median():.0f}")
        ax.axvline(df[col].mean(), color="#E0A100", linestyle=":", label=f"среднее = {df[col].mean():.0f}")
        ax.set(xlabel=NUM_RU[col], ylabel="Число клиентов", title=NUM_RU[col])
        ax.legend()
    add("hist", "Гистограммы непрерывных признаков", "02_hist_continuous.png", fig)

    # 3. Дискретные числовые признаки (столбчатые диаграммы частот)
    fig, axes = plt.subplots(1, 4, figsize=(16, 3.8))
    for ax, col in zip(axes, DISCRETE):
        sns.countplot(data=df, x=col, color="#3E6FB0", ax=ax)
        ax.set(xlabel=NUM_RU[col], ylabel="Число клиентов", title=NUM_RU[col])
    add("discrete", "Дискретные числовые признаки", "03_discrete_counts.png", fig)

    # 4. Boxplot: непрерывные признаки по статусу кредита
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, col in zip(axes, CONTINUOUS):
        sns.boxplot(data=df, x="credit_risk_ru", y=col, order=order, hue="credit_risk_ru",
                    palette=RISK_COLORS, legend=False, ax=ax)
        ax.set(xlabel="Статус кредита", ylabel=NUM_RU[col], title=NUM_RU[col])
    add("box_risk", "Boxplot по статусу кредита", "04_boxplot_by_risk.png", fig)

    # 5. Boxplot суммы кредита по целям (логарифмическая шкала)
    med = df.groupby("purpose")["credit_amount"].median().sort_values()
    fig, ax = plt.subplots(figsize=(9, 5.5))
    plot_df = df.assign(purpose_ru=labelled(df, "purpose").astype(object))
    order_purpose = [CODE_LABELS["purpose"][c] for c in med.index]
    sns.boxplot(data=plot_df, y="purpose_ru", x="credit_amount", order=order_purpose,
                hue="purpose_ru", palette="viridis", legend=False, ax=ax)
    ax.set(xscale="log", xlabel="Сумма кредита (DM, лог. шкала)", ylabel="Цель кредита",
           title="Сумма кредита по целям (отсортировано по медиане)")
    add("box_purpose", "Boxplot суммы кредита по целям", "05_boxplot_amount_by_purpose.png", fig)

    # 6. Тепловая карта корреляций (нижний треугольник)
    corr = df[NUMERIC + ["is_bad"]].corr()
    corr_ru = corr.rename(index=NUM_RU, columns=NUM_RU)
    mask = np.triu(np.ones_like(corr_ru, dtype=bool), k=1)
    fig, ax = plt.subplots(figsize=(9, 7.5))
    sns.heatmap(corr_ru, mask=mask, annot=True, fmt=".2f", cmap="coolwarm", vmin=-1, vmax=1,
                square=True, linewidths=0.5, cbar_kws={"label": "r Пирсона"}, ax=ax)
    ax.set_title("Корреляционная матрица числовых признаков")
    add("heatmap", "Тепловая карта корреляций", "06_correlation_heatmap.png", fig)

    # 7. Частоты категориальных признаков (барплоты)
    fig, axes = plt.subplots(5, 3, figsize=(17, 20))
    for ax, col in zip(axes.ravel(), CATEGORICAL):
        cats = labelled(df, col)
        counts = pd.Series(cats).value_counts().reindex(cats.categories)
        sns.barplot(x=counts.values, y=counts.index.astype(str), color="#3E6FB0", ax=ax)
        ax.set(title=FEATURE_RU[col], xlabel="Число клиентов", ylabel="")
    for ax in axes.ravel()[len(CATEGORICAL):]:
        ax.axis("off")
    add("cat_freq", "Частоты категориальных признаков", "07_categorical_frequencies.png", fig)

    # 8. Доля плохих кредитов по категориям
    overall = df["is_bad"].mean() * 100
    fig, axes = plt.subplots(5, 3, figsize=(17, 20))
    for ax, col in zip(axes.ravel(), CATEGORICAL):
        cats = labelled(df, col)
        rate = (df.groupby(cats, observed=True)["is_bad"].mean() * 100).reindex(cats.categories).dropna()
        sns.barplot(x=rate.values, y=rate.index.astype(str), color="#D1495B", ax=ax)
        ax.axvline(overall, color="black", linestyle="--", linewidth=1)
        ax.set(title=FEATURE_RU[col], xlabel="Доля плохих кредитов, %", ylabel="", xlim=(0, max(60, rate.max() + 5)))
    for ax in axes.ravel()[len(CATEGORICAL):]:
        ax.axis("off")
    fig.suptitle(f"Доля плохих кредитов по категориям (пунктир - в среднем {overall:.1f}%)", y=1.002, fontsize=14)
    add("bad_rate", "Доля плохих кредитов по категориям", "08_bad_rate_by_category.png", fig)

    # 9. Диаграмма рассеяния: сумма vs срок
    fig, ax = plt.subplots(figsize=(8.5, 6))
    sns.scatterplot(data=df, x="duration_months", y="credit_amount", hue="credit_risk_ru",
                    hue_order=order, palette=RISK_COLORS, alpha=0.55, s=28, ax=ax)
    ax.set(xlabel=NUM_RU["duration_months"], ylabel=NUM_RU["credit_amount"],
           title="Сумма кредита и срок (цвет - статус кредита)")
    ax.legend(title="Статус")
    add("scatter", "Диаграмма рассеяния «срок - сумма»", "09_scatter_amount_duration.png", fig)

    # 10. Доля плохих кредитов по возрастным группам
    by_age = df.groupby(make_age_groups(df), observed=True)["is_bad"].agg(["mean", "count"])
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    sns.barplot(x=by_age.index.astype(str), y=by_age["mean"] * 100, color="#D1495B", ax=ax)
    for i, (rate, n) in enumerate(zip(by_age["mean"] * 100, by_age["count"])):
        ax.text(i, rate + 0.6, f"{rate:.1f}%\n(n={n})", ha="center", fontsize=9)
    ax.axhline(overall, color="black", linestyle="--", linewidth=1)
    ax.set(xlabel="Возрастная группа", ylabel="Доля плохих кредитов, %",
           title="Доля плохих кредитов по возрастным группам", ylim=(0, by_age["mean"].max() * 100 + 10))
    add("age_group", "Доля плохих кредитов по возрасту", "10_bad_rate_by_age_group.png", fig)

    # 11. Значимость признаков: связь с целью и важность в случайном лесу
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.5))
    top = ranking.head(15)
    sns.barplot(data=top, x="association", y="feature_ru", hue="type", dodge=False,
                palette={"числовой": "#3E6FB0", "категориальный": "#E0A100"}, ax=axes[0])
    axes[0].set(xlabel="|r| (числовые) / V Крамера (категориальные)", ylabel="",
                title="Связь признака с плохим кредитом (топ-15)")
    axes[0].legend(title="Тип признака")
    top_rf = rf_table.head(15)
    sns.barplot(data=top_rf, x="importance", y="feature_ru", color="#4C9F70", ax=axes[1])
    axes[1].set(xlabel="Важность (сумма по dummy-столбцам)", ylabel="",
                title="Важность признаков в случайном лесу (топ-15)")
    add("importance", "Значимость признаков", "11_feature_importance.png", fig)
    return figures


# --------------------------------------------------------------------------- #
# 7. SQLite                                                                    #
# --------------------------------------------------------------------------- #
CREATE_SQL = """
CREATE TABLE credits (
    id                      INTEGER PRIMARY KEY,
    checking_status         TEXT    NOT NULL,
    duration_months         INTEGER NOT NULL CHECK (duration_months > 0),
    credit_history          TEXT    NOT NULL,
    purpose                 TEXT    NOT NULL,
    credit_amount           INTEGER NOT NULL CHECK (credit_amount > 0),
    savings                 TEXT    NOT NULL,
    employment_since        TEXT    NOT NULL,
    installment_rate        INTEGER NOT NULL CHECK (installment_rate BETWEEN 1 AND 4),
    personal_status         TEXT    NOT NULL,
    other_debtors           TEXT    NOT NULL,
    residence_since         INTEGER NOT NULL,
    property                TEXT    NOT NULL,
    age                     INTEGER NOT NULL CHECK (age BETWEEN 18 AND 100),
    other_installment_plans TEXT    NOT NULL,
    housing                 TEXT    NOT NULL,
    existing_credits        INTEGER NOT NULL,
    job                     TEXT    NOT NULL,
    num_dependents          INTEGER NOT NULL,
    telephone               TEXT    NOT NULL,
    foreign_worker          TEXT    NOT NULL,
    credit_risk             TEXT    NOT NULL CHECK (credit_risk IN ('good', 'bad')),
    is_bad                  INTEGER NOT NULL CHECK (is_bad IN (0, 1))
);
CREATE TABLE code_dict (
    attribute    TEXT NOT NULL,
    code         TEXT NOT NULL,
    description  TEXT NOT NULL,
    PRIMARY KEY (attribute, code)
);
CREATE INDEX idx_credits_purpose ON credits (purpose);
CREATE INDEX idx_credits_risk    ON credits (credit_risk);
"""

DB_COLUMNS = ["id"] + [c for c in COLUMNS if c != "target"] + ["credit_risk", "is_bad"]

# Набор SQL-запросов: (заголовок, пояснение, текст запроса)
QUERIES: List[Tuple[str, str, str]] = [
    ("Q1. Выборка: самые крупные кредиты",
     "Простая выборка с условием WHERE, сортировкой ORDER BY и ограничением LIMIT.",
     """SELECT id, purpose, duration_months, credit_amount, age, credit_risk
FROM credits
WHERE credit_amount > 10000
ORDER BY credit_amount DESC
LIMIT 10;"""),
    ("Q2. Выборка с JOIN: молодые клиенты с плохим кредитом",
     "Фильтрация по нескольким условиям и подстановка расшифровки цели кредита из справочника.",
     """SELECT c.id, d.description AS purpose_name, c.credit_amount, c.duration_months, c.age
FROM credits AS c
JOIN code_dict AS d ON d.attribute = 'purpose' AND d.code = c.purpose
WHERE c.credit_risk = 'bad' AND c.age < 25
ORDER BY c.credit_amount DESC
LIMIT 10;"""),
    ("Q3. Количество клиентов по целям кредита",
     "Группировка GROUP BY, COUNT и вычисление доли с помощью подзапроса.",
     """SELECT d.description AS purpose_name,
       COUNT(*) AS clients,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM credits), 1) AS share_pct
FROM credits AS c
JOIN code_dict AS d ON d.attribute = 'purpose' AND d.code = c.purpose
GROUP BY c.purpose, d.description
ORDER BY clients DESC;"""),
    ("Q4. Средний кредит по статусу кредитования",
     "Агрегатные функции AVG, MIN, MAX по группам хороших и плохих заёмщиков.",
     """SELECT credit_risk,
       COUNT(*) AS clients,
       ROUND(AVG(credit_amount), 1) AS avg_amount,
       MIN(credit_amount) AS min_amount,
       MAX(credit_amount) AS max_amount,
       ROUND(AVG(duration_months), 1) AS avg_duration,
       ROUND(AVG(age), 1) AS avg_age
FROM credits
GROUP BY credit_risk;"""),
    ("Q5. Средний кредит по целям (HAVING)",
     "Агрегация со справочником и фильтрацией групп через HAVING (не менее 20 клиентов).",
     """SELECT d.description AS purpose_name,
       COUNT(*) AS clients,
       ROUND(AVG(c.credit_amount), 1) AS avg_amount,
       ROUND(AVG(c.duration_months), 1) AS avg_duration
FROM credits AS c
JOIN code_dict AS d ON d.attribute = 'purpose' AND d.code = c.purpose
GROUP BY c.purpose, d.description
HAVING COUNT(*) >= 20
ORDER BY avg_amount DESC;"""),
    ("Q6. Распределение по возрастным группам",
     "Выражение CASE для создания групп; число клиентов, средний кредит, доля плохих кредитов.",
     """SELECT CASE WHEN age < 25 THEN '1: до 25'
            WHEN age < 35 THEN '2: 25-34'
            WHEN age < 45 THEN '3: 35-44'
            WHEN age < 60 THEN '4: 45-59'
            ELSE '5: 60+' END AS age_group,
       COUNT(*) AS clients,
       ROUND(AVG(credit_amount), 0) AS avg_amount,
       ROUND(100.0 * SUM(is_bad) / COUNT(*), 1) AS bad_pct
FROM credits
GROUP BY age_group
ORDER BY age_group;"""),
    ("Q7. Доля плохих кредитов по состоянию текущего счёта",
     "Условная агрегация: SUM(is_bad) / COUNT(*) в разрезе категорий.",
     """SELECT d.description AS checking_status,
       COUNT(*) AS clients,
       SUM(c.is_bad) AS bad_clients,
       ROUND(100.0 * SUM(c.is_bad) / COUNT(*), 1) AS bad_pct
FROM credits AS c
JOIN code_dict AS d ON d.attribute = 'checking_status' AND d.code = c.checking_status
GROUP BY c.checking_status, d.description
ORDER BY bad_pct DESC;"""),
    ("Q8. Подзапрос: кредиты выше среднего",
     "Скалярный подзапрос в WHERE; сравнение хороших и плохих заёмщиков среди крупных кредитов.",
     """SELECT credit_risk, COUNT(*) AS above_avg_clients
FROM credits
WHERE credit_amount > (SELECT AVG(credit_amount) FROM credits)
GROUP BY credit_risk;"""),
    ("Q9. Оконная функция: самый крупный кредит в каждой цели",
     "CTE и ROW_NUMBER() OVER (PARTITION BY ...) - рейтинг внутри групп.",
     """WITH ranked AS (
    SELECT id, purpose, credit_amount, duration_months, age,
           ROW_NUMBER() OVER (PARTITION BY purpose ORDER BY credit_amount DESC) AS rn
    FROM credits
)
SELECT r.id, d.description AS purpose_name, r.credit_amount, r.duration_months, r.age
FROM ranked AS r
JOIN code_dict AS d ON d.attribute = 'purpose' AND d.code = r.purpose
WHERE r.rn = 1
ORDER BY r.credit_amount DESC;"""),
    ("Q10. Сегментация: долгие и крупные кредиты",
     "Сегмент задаётся логическим условием в CASE; сравнивается доля плохих кредитов в сегментах.",
     """SELECT CASE WHEN duration_months > 24 AND credit_amount > 5000
            THEN 'срок > 24 мес. и сумма > 5000 DM'
            ELSE 'остальные кредиты' END AS segment,
       COUNT(*) AS clients,
       ROUND(100.0 * SUM(is_bad) / COUNT(*), 1) AS bad_pct
FROM credits
GROUP BY segment
ORDER BY bad_pct DESC;"""),
]


def build_database(df: pd.DataFrame, db_path: Path) -> sqlite3.Connection:
    """Создать базу SQLite, таблицы и вставить данные (параметризованный executemany)."""
    if db_path.exists():
        db_path.unlink()  # пересоздаём базу с нуля, чтобы запуск был воспроизводимым
    conn = sqlite3.connect(db_path)
    conn.executescript(CREATE_SQL)
    placeholders = ", ".join("?" for _ in DB_COLUMNS)
    rows = df[DB_COLUMNS].astype(object).to_numpy().tolist()  # python-типы вместо numpy
    with conn:  # транзакция: фиксируется при успехе, откатывается при ошибке
        conn.executemany(f"INSERT INTO credits ({', '.join(DB_COLUMNS)}) VALUES ({placeholders})", rows)
        dictionary = [(attr, code, text) for attr, mapping in CODE_LABELS.items() for code, text in mapping.items()]
        conn.executemany("INSERT INTO code_dict (attribute, code, description) VALUES (?, ?, ?)", dictionary)
    return conn


def run_queries(conn: sqlite3.Connection) -> List[Dict[str, object]]:
    """Выполнить все запросы из QUERIES и вернуть результаты в виде DataFrame."""
    results = []
    for title, description, sql in QUERIES:
        results.append({"title": title, "description": description, "sql": sql,
                        "result": pd.read_sql_query(sql, conn)})
    return results


def cross_check_sql(df: pd.DataFrame, conn: sqlite3.Connection) -> Dict[str, bool]:
    """Сверить результаты SQL с расчётами pandas (контроль корректности вставки)."""
    sql_total = conn.execute("SELECT COUNT(*) FROM credits").fetchone()[0]
    sql_avg = conn.execute("SELECT AVG(credit_amount) FROM credits").fetchone()[0]
    sql_bad = conn.execute("SELECT SUM(is_bad) FROM credits").fetchone()[0]
    return {
        "число строк совпадает": sql_total == len(df),
        "средняя сумма кредита совпадает": bool(np.isclose(sql_avg, df["credit_amount"].mean())),
        "число плохих кредитов совпадает": sql_bad == int(df["is_bad"].sum()),
    }


# --------------------------------------------------------------------------- #
# 8. Главная функция                                                           #
# --------------------------------------------------------------------------- #
def save_tables(results_dir: Path, tables: Dict[str, pd.DataFrame]) -> None:
    """Сохранить таблицы результатов в CSV (UTF-8 с BOM - корректно открываются в Excel)."""
    results_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(results_dir / f"{name}.csv", encoding="utf-8-sig")


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Лабораторная работа 3: анализ German Credit Data")
    parser.add_argument("--data", type=Path, default=BASE_DIR / "data" / "german.data",
                        help="путь к german.data (если файла нет - будет скачан с UCI)")
    parser.add_argument("--out", type=Path, default=BASE_DIR, help="каталог для результатов")
    parser.add_argument("--no-report", action="store_true", help="не формировать отчёт Word")
    parser.add_argument("--author", default="[Фамилия Имя Отчество]")
    parser.add_argument("--group", default="[номер группы]")
    parser.add_argument("--university", default="Белорусский государственный университет")
    parser.add_argument("--faculty", default="Факультет прикладной математики и информатики")
    parser.add_argument("--lab-number", default="3")
    return parser.parse_args(argv)


def main(argv: List[str] | None = None) -> int:
    args = parse_args(argv)
    out: Path = args.out
    fig_dir, res_dir = out / "figures", out / "results"

    print("1. Загрузка данных")
    if not args.data.exists():
        try:
            download_german_data(args.data)
        except RuntimeError as exc:
            print(f"ОШИБКА: {exc}")
            return 1
    raw = load_raw_data(args.data)
    print(f"  Файл: {args.data}; строк: {raw.shape[0]}, столбцов: {raw.shape[1]}")

    print("2. Подготовка данных")
    df, info = prepare_data(raw)
    print(f"  Пропусков всего: {int(info['missing_log']['missing'].sum())}; дубликатов: {info['duplicates']}")

    print("3. Кодирование категориальных признаков")
    df_label, df_onehot, encoding_table = encode_categorical(df)
    df_encoded = pd.concat([df[["id"] + NUMERIC + ["is_bad"]], df_label], axis=1)
    print(f"  Label encoding: {df_label.shape[1]} столбцов; one-hot: {df_onehot.shape[1]} столбцов")

    print("4. Статистика, корреляции, группировки")
    num_desc = describe_numeric(df)
    cat_freq = category_frequencies(df)
    corr_pearson = df[NUMERIC + ["is_bad"]].corr()
    corr_spearman = df[NUMERIC + ["is_bad"]].corr(method="spearman")
    aggs = aggregations(df)
    ranking = feature_ranking(df, df_label)
    rf_table, rf_scores = random_forest_importance(df, df_onehot)
    print(f"  Случайный лес: ROC AUC = {rf_scores['auc_mean']:.3f} ± {rf_scores['auc_std']:.3f}")

    print("5. Построение графиков")
    figures = plot_all(df, ranking, rf_table, fig_dir)
    print(f"  Сохранено графиков: {len(figures)} -> {fig_dir}")

    print("6. SQLite")
    db_path = out / "german_credit.db"
    conn = build_database(df, db_path)
    queries = run_queries(conn)
    checks = cross_check_sql(df, conn)
    conn.close()
    for q in queries:
        print(f"\n--- {q['title']} ---\n{q['result'].head(10).to_string(index=False)}")
    print(f"\n  База данных: {db_path}; проверки: {checks}")

    save_tables(res_dir, {
        "clean_data": df.set_index("id"),
        "encoded_data": df_encoded.set_index("id"),
        "encoding_table": encoding_table.set_index("feature"),
        "numeric_description": num_desc,
        "category_frequencies": cat_freq.set_index("feature"),
        "corr_pearson": corr_pearson,
        "corr_spearman": corr_spearman,
        "feature_ranking": ranking.set_index("feature"),
        "rf_importance": rf_table.set_index("feature"),
        "by_purpose": aggs["by_purpose"].set_index("purpose"),
        "by_age_group": aggs["by_age"].set_index("age_group"),
        "pivot_status_history": aggs["pivot_status_history"],
        **{f"sql_{i + 1:02d}": q["result"].set_index(q["result"].columns[0]) for i, q in enumerate(queries)},
    })

    results = {
        "df": df, "info": info, "encoding_table": encoding_table, "df_label": df_label,
        "df_onehot": df_onehot, "num_desc": num_desc, "cat_freq": cat_freq,
        "corr_pearson": corr_pearson, "corr_spearman": corr_spearman, "aggs": aggs,
        "ranking": ranking, "rf_table": rf_table, "rf_scores": rf_scores,
        "figures": figures, "queries": queries, "checks": checks,
        "fig_dir": fig_dir, "db_path": db_path, "data_path": args.data,
        "meta": {"author": args.author, "group": args.group, "university": args.university,
                 "faculty": args.faculty, "lab_number": args.lab_number},
    }

    if not args.no_report:
        print("7. Формирование отчёта Word")
        try:
            from report_builder import build_report  # локальный модуль рядом со скриптом
            report_path = build_report(results, out / "Отчет_Лабораторная_работа_3.docx")
            print(f"  Отчёт: {report_path}")
        except ImportError as exc:
            print(f"  Отчёт не создан: {exc}. Установите пакет: pip install python-docx")
    print("\nГотово.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
