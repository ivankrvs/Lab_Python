"""app.py – веб-интерфейс программы (Gradio): распознавание файла и оценка на корпусе.

Запуск: python app.py            (затем открыть http://127.0.0.1:7860)
        python app.py --share    (публичная ссылка, удобно для Colab)
"""
import argparse
import time

import gradio as gr

import asr_core as core
import data
import models

SOURCES = {"Common Voice (папка с test.tsv и clips/)": "cv",
           "FLEURS fr_fr (Hugging Face)": "fleurs",
           "Своя папка (аудио + .txt)": "folder"}
CLASS_COLS = list(core.CLASS_NAMES)


def recognize(audio_path, model_name, reference):
    if not audio_path:
        return "Загрузите или запишите аудио.", "", "", [], []
    wav = data.load_audio(audio_path)
    m = models.get_model(model_name)
    t0 = time.perf_counter()
    hyp = models.transcribe(m, wav)
    dt = time.perf_counter() - t0
    dur = len(wav) / data.SR
    hyp_n = core.normalize(hyp)
    info = (f"Длительность: {dur:.1f} с; время обработки: {dt:.2f} с; RTF: {dt / dur:.3f}; "
            f"устройство: {models.device()}")
    diff, rows = [], []
    if reference and reference.strip():
        ref_n = core.normalize(reference)
        r = core.evaluate([(ref_n, hyp_n)], bootstrap=False)
        info += (f"\nWER: {r['WER']:.2f} %   CER: {r['CER']:.2f} %   "
                 f"(замен {r['S']}, пропусков {r['D']}, вставок {r['I']}, слов в эталоне {r['N']})")
        diff = core.diff_tokens(ref_n, hyp_n)
        rows = core.error_table(ref_n, hyp_n)
    return hyp, hyp_n, info, diff, rows


def run_dataset(source_label, path, n, model_names, snr, progress=gr.Progress()):
    if not model_names:
        return [], "Выберите хотя бы одну модель."
    items = data.load(SOURCES[source_label], path, int(n))
    if not items:
        return [], "Данные не найдены: проверьте путь и структуру папки."
    rows = []
    total = len(model_names) * len(items)
    done = 0
    for name in model_names:
        m = models.get_model(name)
        pairs, tp, ta = [], 0.0, 0.0
        for wav, ref, _ in items:
            if snr is not None and snr != "" and float(snr) < 100:
                wav = data.add_noise(wav, float(snr))
            t0 = time.perf_counter()
            hyp = models.transcribe(m, wav)
            tp += time.perf_counter() - t0
            ta += len(wav) / data.SR
            pairs.append((core.normalize(ref), core.normalize(hyp)))
            done += 1
            progress(done / total, desc=f"{name}: {done}/{total}")
        r = core.evaluate(pairs)
        rows.append([name, r["N_utt"], round(r["WER"], 2), f"[{r['WER_CI'][0]:.2f}; {r['WER_CI'][1]:.2f}]",
                     round(r["CER"], 2), round(r["K"], 2) if r["K"] else None, round(tp / ta, 3)]
                    + [r["classes"].get(c, 0) for c in CLASS_COLS])
    return rows, f"Готово: {len(items)} высказываний, {len(model_names)} моделей."


def build():
    names = list(models.MODELS)
    with gr.Blocks(title="Распознавание французской речи") as demo:
        gr.Markdown("# Распознавание французской речи\nСравнение Whisper, XLSR-53 French и SpeechBrain: WER, CER, RTF, анализ ошибок.")
        with gr.Tab("Один файл"):
            audio = gr.Audio(sources=["upload", "microphone"], type="filepath", label="Аудио (французская речь)")
            model = gr.Dropdown(names, value="Whisper small", label="Модель")
            ref = gr.Textbox(label="Эталонный текст (необязательно, для подсчёта WER и CER)", lines=2)
            btn = gr.Button("Распознать", variant="primary")
            raw = gr.Textbox(label="Результат распознавания")
            norm = gr.Textbox(label="После нормализации")
            info = gr.Textbox(label="Метрики и время", lines=2)
            diff = gr.HighlightedText(label="Сравнение с эталоном", combine_adjacent=False, show_legend=True,
                                      color_map={"замена": "orange", "вставка": "red", "пропуск": "blue"})
            errs = gr.Dataframe(headers=["эталон", "гипотеза", "тип", "класс"], label="Ошибки")
            btn.click(recognize, [audio, model, ref], [raw, norm, info, diff, errs])
        with gr.Tab("Оценка на корпусе"):
            src = gr.Dropdown(list(SOURCES), value=list(SOURCES)[0], label="Источник данных")
            path = gr.Textbox(label="Путь к папке (для Common Voice и своей папки)", placeholder="D:/cv-fr или /content/cv-fr")
            n = gr.Number(value=100, precision=0, label="Число высказываний")
            ms = gr.CheckboxGroup(names, value=["Whisper small"], label="Модели")
            snr = gr.Number(value=100, label="SNR, дБ (100 = без шума)")
            btn2 = gr.Button("Запустить оценку", variant="primary")
            status = gr.Textbox(label="Статус")
            table = gr.Dataframe(headers=["модель", "высказываний", "WER, %", "95 % ДИ", "CER, %", "K = WER/CER", "RTF"]
                                 + [core.CLASS_NAMES[c] for c in CLASS_COLS], label="Результаты")
            btn2.click(run_dataset, [src, path, n, ms, snr], [table, status])
    return demo


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()
    build().queue().launch(share=a.share, server_port=a.port)
