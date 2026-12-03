"""Формирование отчёта Word по результатам анализа (используется python-docx).

Модуль вызывается из german_credit_analysis.py. Все числа и выводы в тексте
вычисляются из результатов анализа, поэтому отчёт всегда соответствует данным.
Структура отчёта соответствует методическим рекомендациям (разделы 1-8).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict, List

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from german_credit_analysis import (
    CATEGORICAL, CODE_LABELS, COLUMNS, CONTINUOUS, DISCRETE, FEATURE_RU, NUM_RU, NUMERIC,
)

FONT = "Times New Roman"


# ------------------------------------------------------------------ форматирование
def num(x: float, digits: int = 2) -> str:
    """Число с десятичной запятой."""
    return f"{x:.{digits}f}".replace(".", ",")


def thousands(x: float) -> str:
    """Целое число с пробелом как разделителем тысяч."""
    return f"{int(round(x)):,}".replace(",", "\u00a0")


def cell_text(value) -> str:
    """Текст ячейки таблицы."""
    if isinstance(value, float):
        return num(value, 2)
    return str(value)


def feat(name: str) -> str:
    """Русское название признака с техническим именем."""
    return f"{FEATURE_RU.get(name, name)} ({name})"


# ------------------------------------------------------------------ примитивы docx
def set_cell_shading(cell, fill: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    props.append(shd)


def set_run_font(run, size: float = None, bold: bool = None, name: str = FONT) -> None:
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


class Report:
    """Небольшая обёртка над python-docx с нужными для отчёта операциями."""

    def __init__(self) -> None:
        self.doc = Document()
        self.figure_no = 0
        self.table_no = 0
        section = self.doc.sections[0]
        section.page_height, section.page_width = Cm(29.7), Cm(21.0)
        section.left_margin, section.right_margin = Cm(3.0), Cm(1.5)
        section.top_margin = section.bottom_margin = Cm(2.0)
        normal = self.doc.styles["Normal"]
        normal.font.name, normal.font.size = FONT, Pt(12)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        normal.element.rPr.rFonts.set(qn("w:cs"), FONT)
        for name, size in (("Heading 1", 15), ("Heading 2", 13), ("Heading 3", 12)):
            style = self.doc.styles[name]
            style.font.name, style.font.size, style.font.bold = FONT, Pt(size), True
            style.font.color.rgb = None
            style.element.rPr.rFonts.set(qn("w:ascii"), FONT)
            style.element.rPr.rFonts.set(qn("w:hAnsi"), FONT)
            style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
            style.element.rPr.rFonts.set(qn("w:cs"), FONT)
            for theme_attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                if style.element.rPr.rFonts.get(qn(theme_attr)) is not None:
                    del style.element.rPr.rFonts.attrib[qn(theme_attr)]
            style.paragraph_format.space_before = Pt(12)
            style.paragraph_format.space_after = Pt(6)
            style.paragraph_format.keep_with_next = True
        self._page_numbers()

    def _page_numbers(self) -> None:
        paragraph = self.doc.sections[0].footer.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run()
        for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
            if kind:
                element = OxmlElement("w:fldChar")
                element.set(qn("w:fldCharType"), kind)
            else:
                element = OxmlElement("w:instrText")
                element.set(qn("xml:space"), "preserve")
                element.text = text
            run._r.append(element)
        set_run_font(run, 11)

    # -- текст
    def h1(self, text: str) -> None:
        self.doc.add_heading(text, level=1)

    def h2(self, text: str) -> None:
        self.doc.add_heading(text, level=2)

    def para(self, text: str, bold: bool = False, italic: bool = False, align=None, indent: bool = True,
             space_after: float = 6) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.15
        if indent:
            p.paragraph_format.first_line_indent = Cm(1.0)
        p.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
        run = p.add_run(text)
        run.bold, run.italic = bold, italic
        set_run_font(run, 12)

    def labelled(self, label: str, text: str) -> None:
        """Абзац вида «**Метка.** текст»."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.line_spacing = 1.15
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        set_run_font(p.add_run(label + " "), 12, True)
        set_run_font(p.add_run(text), 12, False)

    def bullets(self, items: List[str]) -> None:
        for item in items:
            p = self.doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            set_run_font(p.add_run(item), 12)

    def code(self, text: str) -> None:
        """Блок моноширинного кода с серой заливкой."""
        lines = text.strip("\n").split("\n")
        for i, line in enumerate(lines):
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.space_before = pf.space_after = Pt(0)
            pf.left_indent = Cm(0.3)
            pf.keep_with_next = i != len(lines) - 1
            ppr = p._p.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), "F2F2F2")
            ppr.append(shd)
            set_run_font(p.add_run(line if line else " "), 8.5, name="Courier New")
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # -- таблицы и рисунки
    def table(self, frame: pd.DataFrame, caption: str, widths: List[float] = None, font: float = 9) -> None:
        self.table_no += 1
        cap = self.doc.add_paragraph()
        cap.paragraph_format.keep_with_next = True
        cap.paragraph_format.space_after = Pt(3)
        set_run_font(cap.add_run(f"Таблица {self.table_no} — {caption}"), 11, False)
        table = self.doc.add_table(rows=1, cols=len(frame.columns))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, name in enumerate(frame.columns):
            cell = table.rows[0].cells[i]
            cell.text = ""
            set_run_font(cell.paragraphs[0].add_run(str(name)), font, True)
            set_cell_shading(cell, "D9E2F3")
        for row in frame.itertuples(index=False):
            cells = table.add_row().cells
            for i, value in enumerate(row):
                cells[i].text = ""
                run = cells[i].paragraphs[0].add_run(cell_text(value))
                set_run_font(run, font)
                if isinstance(value, (int, float)):
                    cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if widths:
            table.autofit = False
            for column, width in zip(table.columns, widths):
                column.width = Cm(width)
            for row in table.rows:
                for cell, width in zip(row.cells, widths):
                    cell.width = Cm(width)
        header = table.rows[0]._tr.get_or_add_trPr()
        flag = OxmlElement("w:tblHeader")
        flag.set(qn("w:val"), "true")
        header.append(flag)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def figure(self, path: Path, title: str, width_cm: float = 16.0) -> None:
        self.figure_no += 1
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(path), width=Cm(width_cm))
        cap = self.doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(cap.add_run(f"Рисунок {self.figure_no} — {title}"), 11, False)


# ------------------------------------------------------------------ тексты-интерпретации
def skew_phrase(skew: float) -> str:
    if skew > 1:
        return "сильная правосторонняя (положительная) асимметрия"
    if skew > 0.5:
        return "умеренная правосторонняя асимметрия"
    if skew < -1:
        return "сильная левосторонняя асимметрия"
    if skew < -0.5:
        return "умеренная левосторонняя асимметрия"
    return "распределение близко к симметричному"


def extreme_categories(cat_freq: pd.DataFrame, min_count: int = 30, top: int = 3):
    """Категории с наибольшей и наименьшей долей плохих кредитов (с достаточной выборкой)."""
    reliable = cat_freq[cat_freq["count"] >= min_count].copy()
    reliable["name"] = reliable.apply(lambda r: f"{FEATURE_RU[r['feature']]}: «{r['label']}»", axis=1)
    high = reliable.sort_values("bad_pct", ascending=False).head(top)
    low = reliable.sort_values("bad_pct").head(top)
    fmt = lambda t: "; ".join(f"{r['name']} — {num(r['bad_pct'], 1)}% (n={r['count']})" for _, r in t.iterrows())
    return fmt(high), fmt(low)


def build_report(R: Dict[str, object], out_path: Path) -> Path:
    """Собрать отчёт и сохранить в ``out_path``."""
    df: pd.DataFrame = R["df"]
    info, meta = R["info"], R["meta"]
    nd: pd.DataFrame = R["num_desc"]
    cf: pd.DataFrame = R["cat_freq"]
    ranking, rf_table, rf_scores = R["ranking"], R["rf_table"], R["rf_scores"]
    aggs, queries = R["aggs"], R["queries"]
    corr: pd.DataFrame = R["corr_pearson"]
    figs = {f["key"]: f for f in R["figures"]}
    fig_dir: Path = R["fig_dir"]

    n_rows = len(df)
    n_bad = int(df["is_bad"].sum())
    n_good = n_rows - n_bad
    bad_share = 100 * n_bad / n_rows
    rep = Report()

    # ---------------------------------------------------------------- 1. Титульный лист
    center = WD_ALIGN_PARAGRAPH.CENTER
    for text, size, bold, gap in (
        (meta["university"], 14, False, 4), (meta["faculty"], 14, False, 90),
        ("ОТЧЁТ", 20, True, 8), (f"по лабораторной работе № {meta['lab_number']}", 15, False, 8),
        ("Анализ набора данных «German Credit Data»", 16, True, 120),
    ):
        p = rep.doc.add_paragraph()
        p.alignment = center
        p.paragraph_format.space_after = Pt(gap)
        set_run_font(p.add_run(text), size, bold)
    for text in (f"Выполнил: {meta['author']}", f"Группа: {meta['group']}",
                 f"Лабораторная работа №: {meta['lab_number']}",
                 f"Дата выполнения: {date.today().strftime('%d.%m.%Y')}"):
        p = rep.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(4)
        set_run_font(p.add_run(text), 12)
    rep.doc.add_page_break()

    # ---------------------------------------------------------------- 2. Введение
    rep.h1("2. Введение")
    rep.para("Целью работы является анализ набора данных «German Credit Data» (UCI Machine Learning Repository, "
             "Statlog) для выявления факторов, влияющих на статус кредита (хороший или плохой заёмщик), "
             "а также закрепление навыков подготовки данных, описательной статистики, визуализации и работы с "
             "реляционной базой данных.")
    rep.para("Планировалось: загрузить и подготовить данные, закодировать категориальные признаки, описать "
             "числовые и категориальные признаки, исследовать корреляции и группировки, построить графики "
             "(гистограммы, boxplot, тепловая карта, барплоты, диаграмма рассеяния), загрузить данные в SQLite и "
             "выполнить разнообразные SQL-запросы. Использованы библиотеки pandas, numpy, matplotlib, seaborn, "
             "scikit-learn и модуль sqlite3.")
    rep.para("Вопросы исследования: какие признаки сильнее всего связаны с невозвратом кредита; различаются ли "
             "сумма и срок кредита у хороших и плохих заёмщиков; как доля плохих кредитов зависит от цели кредита, "
             "состояния счёта, возраста и других характеристик.")

    # ---------------------------------------------------------------- 3. Загрузка и подготовка
    rep.h1("3. Загрузка и подготовка данных")
    rep.h2("3.1. Источник данных")
    rep.para(f"Данные взяты из файла {Path(R['data_path']).name} набора Statlog (German Credit Data), "
             "опубликованного в UCI Machine Learning Repository (https://archive.ics.uci.edu/dataset/144). "
             "Файл — текстовый, значения разделены пробелами, строка заголовка отсутствует. Если файла нет рядом "
             "со скриптом, он скачивается автоматически (urllib), иначе используется локальная копия.")
    rep.h2("3.2. Структура данных")
    rep.para(f"Набор содержит {thousands(info['raw_shape'][0])} строк и {info['raw_shape'][1]} столбцов: 20 признаков "
             f"(7 числовых и 13 категориальных) и целевую переменную. Столбцам присвоены имена в соответствии со "
             f"спецификацией (german.doc). Целевая переменная исходно кодируется 1 — хороший, 2 — плохой заёмщик; "
             f"дополнительно создан бинарный признак is_bad (1 — плохой кредит) и сквозной идентификатор id.")
    kinds = {c: "числовой" for c in NUMERIC}
    kinds.update({c: "категориальный" for c in CATEGORICAL})
    structure = pd.DataFrame({
        "№": range(1, len(COLUMNS) + 1),
        "Столбец": COLUMNS,
        "Описание": [FEATURE_RU.get(c, "Целевая переменная (1 — хороший, 2 — плохой)") for c in COLUMNS],
        "Тип": [kinds.get(c, "целевой") for c in COLUMNS],
    })
    rep.table(structure, "Столбцы набора данных", [1.0, 4.2, 7.0, 3.3])

    rep.h2("3.3. Обработка пропущенных значений")
    miss_total = int(info["missing_log"]["missing"].sum())
    if miss_total == 0:
        rep.para("Проверка isna() и нестандартных маркеров пропусков («?», «NA», пустые строки) показала, что явных "
                 "пропусков в данных нет. Код всё же содержит общую обработку: числовые пропуски заполнялись бы "
                 "медианой, категориальные — модой, строки без целевой переменной удалялись бы.")
    else:
        rep.para(f"Обнаружено пропущенных значений: {miss_total}. Числовые заполнены медианой, категориальные — модой.")
        rep.table(info["missing_log"][info["missing_log"]["missing"] > 0], "Журнал обработки пропусков")
    hidden = info["hidden_unknown"]
    rep.para("«Скрытые» пропуски — смысловые категории «неизвестно / нет»: " +
             "; ".join(f"{k}: {v} записей ({num(100 * v / n_rows, 1)}%)" for k, v in hidden.items()) +
             ". Они не удалялись и не заменялись, а сохранены как отдельные категории, поскольку отсутствие счёта, "
             "сбережений или имущества само по себе информативно для оценки риска.")
    bad_ranges = {k: v for k, v in info["bad_ranges"].items() if v}
    rep.para("Контроль качества: значения вне допустимых диапазонов " +
             ("не обнаружены (возраст 18–100, срок и сумма кредита положительны, взнос 1–4, цель 1/2)" if not bad_ranges
              else "обнаружены: " + ", ".join(f"{k} — {v}" for k, v in bad_ranges.items())) +
             f"; полных дубликатов строк: {info['duplicates']}; неописанных кодов категорий: "
             f"{sum(len(v) for v in info['unknown_codes'].values())}.")

    rep.h2("3.4. Кодирование категориальных признаков")
    rep.para(f"Закодированы все {len(CATEGORICAL)} категориальных признаков двумя способами. "
             "Label encoding (OrdinalEncoder из scikit-learn) заменяет категорию целым числом; порядок кодов "
             "соответствует порядку категорий в спецификации (для состояния счёта, сбережений и стажа это возрастание "
             "уровня). Такой вариант компактен и подходит для расчёта связей и деревьев решений, но для номинальных "
             f"признаков числа условны. One-hot encoding (pandas.get_dummies) создаёт {R['df_onehot'].shape[1]} бинарных "
             "столбцов и не навязывает порядок; он использован в модели случайного леса. Целевая переменная закодирована "
             "как is_bad (1 — плохой кредит).")
    enc = R["encoding_table"]
    sample = enc[enc["feature"].isin(["checking_status", "savings"])][["feature", "code", "label_encoding", "description"]]
    sample.columns = ["Признак", "Код", "Label encoding", "Описание"]
    rep.table(sample, "Пример соответствия кодов (полная таблица — results/encoding_table.csv)", [4, 2.5, 3.5, 5.5])

    # ---------------------------------------------------------------- 4. Анализ данных
    rep.h1("4. Анализ данных")
    rep.h2("4.1. Описание числовых признаков")
    rep.para("Рассчитаны среднее, стандартное отклонение, минимум, медиана, максимум, асимметрия (skew) и число "
             "выбросов по правилу 1,5·IQR.")
    table = nd[["count", "mean", "std", "min", "50%", "max", "skew", "outliers_iqr"]].copy()
    table.insert(0, "Признак", [NUM_RU[c] for c in table.index])
    table.columns = ["Признак", "N", "Среднее", "Std", "Мин", "Медиана", "Макс", "Асимм.", "Выбросы"]
    rep.table(table, "Описательные статистики числовых признаков", [3.6, 1.1, 1.9, 1.8, 1.5, 1.7, 1.9, 1.4, 1.6], 8.5)

    rep.h2("4.2. Распределения признаков")
    lines = []
    for col in CONTINUOUS:
        r = nd.loc[col]
        side = "превышает" if r["mean"] > r["50%"] else "ниже"
        lines.append(f"{NUM_RU[col]}: среднее {num(r['mean'], 1)} {side} медианы {num(r['50%'], 1)}; "
                     f"{skew_phrase(r['skew'])} (skew = {num(r['skew'])}); выбросов по IQR — {int(r['outliers_iqr'])}.")
    rep.bullets(lines)
    disc = []
    for col in DISCRETE:
        vc = df[col].value_counts()
        disc.append(f"{NUM_RU[col]}: чаще всего значение {vc.index[0]} ({num(100 * vc.iloc[0] / n_rows, 1)}% клиентов), "
                    f"всего различных значений — {len(vc)}.")
    rep.para("Дискретные числовые признаки принимают малое число значений:", indent=False)
    rep.bullets(disc)
    skewed = [NUM_RU[c] for c in CONTINUOUS if abs(nd.loc[c, "skew"]) > 0.5]
    if skewed:
        rep.para("О нормальности можно судить по асимметрии и эксцессу: у признаков «" + "», «".join(skewed) +
                 "» асимметрия выражена, поэтому нормальная модель для них неприменима; при анализе разумно "
                 "использовать медиану, ранговую корреляцию Спирмена и логарифмирование.")
    else:
        rep.para("Асимметрия непрерывных признаков невелика, их распределения близки к симметричным.")

    rep.h2("4.3. Анализ категориальных признаков")
    top = (cf.sort_values("count", ascending=False).groupby("feature", sort=False).head(1).set_index("feature")
           .reindex(CATEGORICAL).reset_index())
    top_table = pd.DataFrame({
        "Признак": [FEATURE_RU[f] for f in top["feature"]],
        "Самая частая категория": top["label"],
        "Клиентов": top["count"], "Доля, %": top["share_pct"], "Плохих, %": top["bad_pct"],
    })
    rep.table(top_table, "Наиболее частые категории (полные частоты — results/category_frequencies.csv)",
              [4.8, 5.2, 2.0, 2.0, 2.2], 9)
    purpose = aggs["by_purpose"]
    p_top = purpose.iloc[0]
    rep.para(f"Среди целей кредита преобладает «{p_top['label']}» ({int(p_top['clients'])} клиентов, "
             f"{num(100 * p_top['clients'] / n_rows, 1)}%).")

    rep.h2("4.4. Группировки и агрегации")
    by_risk = df.groupby("credit_risk_ru")[["duration_months", "credit_amount", "age"]].mean()
    rep.para(f"Хороших заёмщиков {thousands(n_good)} ({num(100 - bad_share, 1)}%), плохих — {thousands(n_bad)} "
             f"({num(bad_share, 1)}%). Средняя сумма кредита у плохих заёмщиков составляет "
             f"{thousands(by_risk.loc['Плохой', 'credit_amount'])} DM против "
             f"{thousands(by_risk.loc['Хороший', 'credit_amount'])} DM у хороших, средний срок — "
             f"{num(by_risk.loc['Плохой', 'duration_months'], 1)} против {num(by_risk.loc['Хороший', 'duration_months'], 1)} мес.")
    by_p = purpose.rename(columns={"label": "Цель", "clients": "Клиентов", "avg_amount": "Средняя сумма, DM",
                                   "avg_duration": "Средний срок, мес.", "bad_pct": "Плохих, %"}).drop(columns="purpose")
    rep.table(by_p, "Группировка по целям кредита", [4.6, 2.2, 3.4, 3.4, 2.4], 9)
    by_age = aggs["by_age"].rename(columns={"age_group": "Возраст", "clients": "Клиентов",
                                            "avg_amount": "Средняя сумма, DM", "bad_pct": "Плохих, %"})
    rep.table(by_age, "Группировка по возрастным группам", [3, 3, 4, 3], 9)

    rep.h2("4.5. Ключевые выводы")
    top3 = ranking.head(3)
    rep.para("Наиболее информативные признаки по силе связи с плохим кредитом (|r| для числовых, V Крамера для "
             "категориальных): " + "; ".join(
                 f"{r['feature_ru']} — {num(r['association'], 3)}" for _, r in top3.iterrows()) +
             f". Случайный лес (5-fold, ROC AUC = {num(rf_scores['auc_mean'], 3)} ± {num(rf_scores['auc_std'], 3)}) "
             "ставит наверху: " + ", ".join(rf_table.head(3)["feature_ru"]) + ".")
    # самая сильная парная корреляция среди числовых признаков (без самих с собой)
    pair_list = [(x, y, corr.loc[x, y]) for i, x in enumerate(NUMERIC) for y in NUMERIC[:i]]
    a, b, r_val = max(pair_list, key=lambda t: abs(t[2]))
    rep.para(f"Среди числовых признаков самая сильная связь — между «{NUM_RU[a]}» и «{NUM_RU[b]}» "
             f"(r = {num(r_val)}): более длительные кредиты, как правило, крупнее.")

    # ---------------------------------------------------------------- 5. Визуальный анализ
    rep.h1("5. Визуальный анализ")
    rep.para("Ниже приведены построенные графики. Для каждого указано, почему выбран данный тип диаграммы, и дана "
             "интерпретация (файлы графиков сохранены в каталоге figures).")

    def show(key: str, why: str, interpretation: str, width: float = 16.0) -> None:
        rep.figure(fig_dir / figs[key]["file"], figs[key]["title"], width)
        rep.labelled("Обоснование выбора.", why)
        rep.labelled("Интерпретация.", interpretation)

    show("balance",
         "Столбчатая диаграмма наглядно показывает соотношение двух классов целевой переменной.",
         f"Хороших заёмщиков {n_good} ({num(100 - bad_share, 1)}%), плохих — {n_bad} ({num(bad_share, 1)}%). " +
         ("Классы несбалансированы, поэтому при обучении моделей полезно использовать class_weight и метрику "
          "ROC AUC, а не только долю верных ответов." if min(bad_share, 100 - bad_share) < 40 else
          "Классы близки по размеру."), 10.5)
    hist_txt = " ".join(
        f"{NUM_RU[c]}: {skew_phrase(nd.loc[c, 'skew'])} (skew = {num(nd.loc[c, 'skew'])}), медиана {num(nd.loc[c, '50%'], 0)}, "
        f"среднее {num(nd.loc[c, 'mean'], 0)}." for c in CONTINUOUS)
    show("hist",
         "Гистограмма с ядерной оценкой плотности (KDE) подходит для непрерывных признаков: показывает форму "
         "распределения, асимметрию и хвосты; вертикальные линии отмечают медиану и среднее.", hist_txt)
    disc_txt = " ".join(f"{NUM_RU[c]}: чаще всего {df[c].value_counts().index[0]}." for c in DISCRETE)
    show("discrete",
         "Для признаков с несколькими целыми значениями гистограмма с интервалами не нужна — используются "
         "столбчатые диаграммы частот.", disc_txt)
    med = df.groupby("credit_risk_ru")[CONTINUOUS].median()
    bx = (f"Медианная сумма кредита у плохих заёмщиков {thousands(med.loc['Плохой', 'credit_amount'])} DM, у хороших — "
          f"{thousands(med.loc['Хороший', 'credit_amount'])} DM; медианный срок — {num(med.loc['Плохой', 'duration_months'], 0)} "
          f"и {num(med.loc['Хороший', 'duration_months'], 0)} мес.; медианный возраст — "
          f"{num(med.loc['Плохой', 'age'], 0)} и {num(med.loc['Хороший', 'age'], 0)} лет. Выбросы (точки за «усами») есть у "
          f"суммы кредита ({int(nd.loc['credit_amount', 'outliers_iqr'])}), срока ({int(nd.loc['duration_months', 'outliers_iqr'])}) "
          f"и возраста ({int(nd.loc['age', 'outliers_iqr'])}); это допустимые значения (крупные и "
          "долгосрочные кредиты, пожилые клиенты), поэтому они не удалялись.")
    show("box_risk",
         "Boxplot сравнивает распределения в двух группах по медиане, квартилям и выбросам.", bx)
    med_p = df.groupby("purpose")["credit_amount"].median()
    big = purpose[purpose["clients"] >= 20].set_index("purpose")
    med_big = med_p[big.index].sort_values()
    show("box_purpose",
         "Несколько boxplot на одной оси позволяют сравнить цели кредита; логарифмическая шкала нужна из-за сильно "
         "скошенной суммы.",
         f"Наименьшая медианная сумма среди целей с n ≥ 20 — «{CODE_LABELS['purpose'][med_big.index[0]]}» "
         f"({thousands(med_big.iloc[0])} DM), наибольшая — «{CODE_LABELS['purpose'][med_big.index[-1]]}» "
         f"({thousands(med_big.iloc[-1])} DM). Ширина «ящиков» показывает разброс сумм внутри каждой цели.", 15.0)
    top_c = pd.DataFrame(corr["is_bad"].drop("is_bad").abs().sort_values(ascending=False))
    best_f = top_c.index[0]
    show("heatmap",
         "Тепловая карта — компактный способ показать матрицу парных корреляций; диверг. палитра с центром в нуле "
         "различает положительные и отрицательные связи. Показан нижний треугольник.",
         f"Самая сильная связь между признаками — «{NUM_RU[a]}» и «{NUM_RU[b]}» (r = {num(r_val)}). С целевой "
         f"переменной сильнее всего коррелирует «{NUM_RU[best_f]}» (r = {num(corr.loc[best_f, 'is_bad'])}); "
         f"остальные коэффициенты ещё меньше по модулю — линейные связи числовых признаков с невозвратом "
         f"{'слабые' if top_c.iloc[0, 0] < 0.3 else 'умеренные'} (максимум |r| = {num(top_c.iloc[0, 0])}).", 14.0)
    freq_txt = " ".join(
        f"{FEATURE_RU[c]}: «{top.set_index('feature').loc[c, 'label']}» — {num(top.set_index('feature').loc[c, 'share_pct'], 1)}%."
        for c in ("checking_status", "credit_history", "purpose", "housing"))
    show("cat_freq",
         "Горизонтальные барплоты удобны для категорий с длинными подписями; категории расположены в порядке "
         "спецификации.", "Самые частые категории: " + freq_txt, 15.5)
    high, low = extreme_categories(cf)
    show("bad_rate",
         "Барплот доли плохих кредитов в каждой категории показывает связь категориальных признаков с целевой "
         "переменной; пунктир — общая доля плохих кредитов.",
         f"Наиболее рискованные категории (n ≥ 30): {high}. Наименее рискованные: {low}. Для малых категорий доли "
         "нестабильны, поэтому выводы по ним осторожны.", 15.5)
    r_sc = df["duration_months"].corr(df["credit_amount"])
    seg = (df["duration_months"] > 24) & (df["credit_amount"] > 5000)
    seg_bad = 100 * df.loc[seg, "is_bad"].mean() if seg.any() else float("nan")
    show("scatter",
         "Диаграмма рассеяния показывает совместное распределение двух непрерывных признаков и, через цвет, "
         "принадлежность к классу.",
         f"Связь суммы и срока: r = {num(r_sc)}. В области длинных сроков (более 24 мес.) и крупных сумм "
         f"(более 5000 DM) находится {int(seg.sum())} клиентов, доля плохих кредитов среди них — {num(seg_bad, 1)}% "
         f"({'выше' if seg_bad > bad_share else 'не выше'} общей {num(bad_share, 1)}%).", 14.0)
    ba = aggs["by_age"]
    show("age_group",
         "Столбчатая диаграмма по упорядоченным возрастным группам с подписями доли и размера группы.",
         "Доля плохих кредитов по группам: " + "; ".join(
             f"{r['age_group']} — {num(r['bad_pct'], 1)}% (n={int(r['clients'])})" for _, r in ba.iterrows()) +
         f". Общая доля — {num(bad_share, 1)}%.", 12.5)
    show("importance",
         "Два сравнимых рейтинга: простая статистическая связь с целью и важность признаков в нелинейной модели "
         "(случайный лес).",
         "По силе связи лидируют: " + ", ".join(ranking.head(5)["feature_ru"]) + ". По важности в случайном лесу: " +
         ", ".join(rf_table.head(5)["feature_ru"]) + f". Качество модели: ROC AUC = {num(rf_scores['auc_mean'], 3)} "
         f"(± {num(rf_scores['auc_std'], 3)}) при 5-кратной кросс-валидации.", 16.0)

    # ---------------------------------------------------------------- 6. SQLite
    rep.h1("6. Работа с базой данных SQLite")
    rep.h2("6.1. Создание базы данных и таблиц")
    rep.para("Создана база german_credit.db с двумя таблицами. Таблица credits содержит обработанные данные: "
             "первичный ключ id, 20 признаков (категории хранятся кодами, например A11), статус кредита credit_risk "
             "(good/bad) и бинарный признак is_bad; на столбцы наложены ограничения NOT NULL и CHECK (допустимые "
             "диапазоны). Справочник code_dict (attribute, code, description) расшифровывает коды и используется в "
             "запросах через JOIN. Для ускорения группировок созданы индексы по purpose и credit_risk.")
    schema = pd.DataFrame({
        "Таблица": ["credits"] * 4 + ["code_dict"] * 3,
        "Столбец": ["id", "duration_months, credit_amount, age, …", "checking_status, purpose, … (13 шт.)",
                    "credit_risk, is_bad", "attribute", "code", "description"],
        "Тип / ограничения": ["INTEGER PRIMARY KEY", "INTEGER NOT NULL, CHECK по диапазонам", "TEXT NOT NULL",
                              "TEXT / INTEGER, CHECK", "TEXT, часть PK", "TEXT, часть PK", "TEXT NOT NULL"],
    })
    rep.table(schema, "Структура таблиц", [3, 6.5, 6])
    rep.h2("6.2. Вставка данных")
    rep.para("Данные вставляются пакетно параметризованным запросом внутри транзакции:")
    rep.code("with conn:\n    conn.executemany(\n"
             "        \"INSERT INTO credits (id, checking_status, ...) VALUES (?, ?, ...)\", rows)\n"
             "    conn.executemany(\n        \"INSERT INTO code_dict (attribute, code, description) VALUES (?, ?, ?)\", dictionary)")
    chk = R["checks"]
    rep.para(f"Вставлено {thousands(n_rows)} записей. Контрольная сверка с pandas: " +
             "; ".join(f"{k} — {'да' if v else 'НЕТ'}" for k, v in chk.items()) + ".")

    rep.h2("6.3. SQL-запросы и результаты")
    comments = sql_comments(queries, n_rows, bad_share)
    for q, comment in zip(queries, comments):
        rep.labelled(q["title"] + ".", q["description"])
        rep.code(q["sql"])
        result = q["result"].head(10)
        rep.table(result, "Результат запроса" + (" (первые 10 строк)" if len(q["result"]) > 10 else ""), font=8.5)
        rep.labelled("Результат.", comment)

    # ---------------------------------------------------------------- 7. Итоговые выводы
    rep.h1("7. Итоговые выводы")
    top_feat = ", ".join(ranking.head(4)["feature_ru"])
    rf_feat = ", ".join(rf_table.head(4)["feature_ru"])
    both = [f for f in ranking.head(5)["feature_ru"] if f in set(rf_table.head(5)["feature_ru"])]
    rep.bullets([
        f"Наиболее значимые признаки (по связи с целью): {top_feat}. По случайному лесу: {rf_feat}."
        + (f" В обоих рейтингах в первой пятёрке: {', '.join(both)}." if both else ""),
        f"Доля плохих кредитов в выборке — {num(bad_share, 1)}%. Самые рискованные категории: {high}.",
        f"Самые надёжные категории: {low}.",
        f"Связь числовых признаков с невозвратом линейно {'слабая' if top_c.iloc[0, 0] < 0.3 else 'умеренная'} "
        f"(максимум |r| = {num(top_c.iloc[0, 0])}, признак «{NUM_RU[best_f]}»); срок и сумма кредита взаимосвязаны "
        f"(r = {num(r_val)}).",
        (f"Распределения признаков «{'», «'.join(skewed)}» заметно асимметричны, поэтому для их описания лучше "
         "использовать медиану." if skewed else "Распределения непрерывных признаков близки к симметричным."),
        f"Модель случайного леса различает классы с ROC AUC ≈ {num(rf_scores['auc_mean'], 2)}, то есть признаков "
        "достаточно для содержательной, но не идеальной оценки риска.",
    ])
    rep.para("Рекомендации: при оценке заявки в первую очередь учитывать признаки с наибольшей значимостью (" +
             top_feat + "); " + (f"для сегмента долгих (более 24 мес.) и крупных (более 5000 DM) кредитов, где доля "
                                 f"плохих кредитов равна {num(seg_bad, 1)}%, " if seg.any() else "") +
             "применять усиленную проверку или обеспечение, если эта доля превышает общую; учитывать, что ошибка "
             "выдачи плохого кредита обычно дороже отказа хорошему клиенту (в описании набора задана матрица "
             "стоимости ошибок 5:1).", indent=False)

    # ---------------------------------------------------------------- 8. Заключение
    rep.h1("8. Заключение")
    rep.para("В работе выполнен полный цикл анализа набора «German Credit Data»: загрузка и проверка данных, "
             "кодирование категориальных признаков, описательная статистика, корреляционный и групповой анализ, "
             "11 графиков (гистограммы, boxplot, тепловая карта, барплоты, диаграмма рассеяния), создание базы SQLite "
             f"и {len(queries)} SQL-запросов (выборки, JOIN, группировки, подзапросы, оконная функция). "
             "Дополнительно оценена значимость признаков (V Крамера, взаимная информация, случайный лес).")
    rep.para("Направления развития: подбор и сравнение моделей классификации с учётом матрицы стоимости ошибок, "
             "калибровка порога решения, анализ взаимодействий признаков и построение скоринговой карты, "
             "проверка устойчивости выводов на исправленной версии набора (South German Credit).")
    out_path = Path(out_path)
    rep.doc.save(out_path)
    return out_path


def sql_comments(queries: List[Dict[str, object]], n_rows: int, bad_share: float) -> List[str]:
    """Краткие выводы по результатам каждого SQL-запроса (по фактическим данным)."""
    r = [q["result"] for q in queries]
    out: List[str] = []
    q1 = r[0]
    out.append(f"Крупнейший кредит — {thousands(q1['credit_amount'].iloc[0])} DM; среди {len(q1)} крупнейших "
               f"кредитов плохих — {int((q1['credit_risk'] == 'bad').sum())}.")
    q2 = r[1]
    out.append(f"Выбрано строк: {len(q2)}" + (f"; чаще всего встречается цель «{q2['purpose_name'].mode().iloc[0]}»."
                                               if len(q2) else "."))
    q3 = r[2]
    out.append(f"Самая частая цель — «{q3['purpose_name'].iloc[0]}» ({int(q3['clients'].iloc[0])} клиентов, "
               f"{num(q3['share_pct'].iloc[0], 1)}%); самая редкая — «{q3['purpose_name'].iloc[-1]}» "
               f"({int(q3['clients'].iloc[-1])}).")
    q4 = r[3].set_index("credit_risk")
    ratio = q4.loc["bad", "avg_amount"] / q4.loc["good", "avg_amount"]
    out.append(f"Средний кредит плохих заёмщиков — {thousands(q4.loc['bad', 'avg_amount'])} DM, хороших — "
               f"{thousands(q4.loc['good', 'avg_amount'])} DM (отношение {num(ratio)}); средний срок "
               f"{num(q4.loc['bad', 'avg_duration'], 1)} и {num(q4.loc['good', 'avg_duration'], 1)} мес.")
    q5 = r[4]
    out.append(f"Наибольший средний кредит — «{q5['purpose_name'].iloc[0]}» ({thousands(q5['avg_amount'].iloc[0])} DM), "
               f"наименьший — «{q5['purpose_name'].iloc[-1]}» ({thousands(q5['avg_amount'].iloc[-1])} DM); "
               "цели с числом клиентов менее 20 исключены условием HAVING.")
    q6 = r[5]
    worst = q6.sort_values("bad_pct", ascending=False).iloc[0]
    out.append(f"Наибольшая доля плохих кредитов — в группе «{worst['age_group'][3:]}» ({num(worst['bad_pct'], 1)}%, "
               f"n={int(worst['clients'])}); общая доля — {num(bad_share, 1)}%.")
    q7 = r[6]
    out.append(f"Самая высокая доля плохих кредитов при статусе счёта «{q7['checking_status'].iloc[0]}» "
               f"({num(q7['bad_pct'].iloc[0], 1)}%), самая низкая — «{q7['checking_status'].iloc[-1]}» "
               f"({num(q7['bad_pct'].iloc[-1], 1)}%).")
    q8 = r[7].set_index("credit_risk")["above_avg_clients"]
    total8 = int(q8.sum())
    bad8 = int(q8.get("bad", 0))
    out.append(f"Кредитов выше среднего — {total8}, из них плохих {bad8} ({num(100 * bad8 / total8, 1)}%) — "
               f"{'выше' if 100 * bad8 / total8 > bad_share else 'не выше'} общей доли {num(bad_share, 1)}%.")
    q9 = r[8]
    out.append(f"Максимальный кредит в выборке — {thousands(q9['credit_amount'].iloc[0])} DM "
               f"(цель «{q9['purpose_name'].iloc[0]}»); запрос вернул по одному лидеру для каждой из {len(q9)} целей.")
    q10 = r[9].set_index("segment")
    seg = q10.index[0]
    out.append(f"Сегмент «{seg}» имеет долю плохих кредитов {num(q10['bad_pct'].iloc[0], 1)}% "
               f"(n={int(q10['clients'].iloc[0])}) против {num(q10['bad_pct'].iloc[-1], 1)}% в сегменте "
               f"«{q10.index[-1]}».")
    return out
