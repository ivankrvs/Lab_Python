"""models.py – обёртки над системами распознавания (Whisper, XLSR-53 French, SpeechBrain)."""
import gc

SR = 16000
MODELS = {
    "Whisper tiny": ("whisper", "openai/whisper-tiny"),
    "Whisper base": ("whisper", "openai/whisper-base"),
    "Whisper small": ("whisper", "openai/whisper-small"),
    "Whisper medium": ("whisper", "openai/whisper-medium"),
    "Whisper large-v3": ("whisper", "openai/whisper-large-v3"),
    "XLSR-53 French (facebook)": ("xlsr", "facebook/wav2vec2-large-xlsr-53-french"),
    "SpeechBrain wav2vec2+CTC (CV-FR)": ("sb", "speechbrain/asr-wav2vec2-commonvoice-fr"),
}
SHORT = {"tiny": "Whisper tiny", "base": "Whisper base", "small": "Whisper small", "medium": "Whisper medium",
         "large-v3": "Whisper large-v3", "xlsr": "XLSR-53 French (facebook)", "sb": "SpeechBrain wav2vec2+CTC (CV-FR)"}
_CACHE = {}


def device():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


class Whisper:
    def __init__(self, ident):
        import torch
        from transformers import pipeline
        dev = device()
        self.pipe = pipeline("automatic-speech-recognition", model=ident, device=dev, chunk_length_s=30,
                             torch_dtype=torch.float16 if dev == "cuda" else torch.float32)

    def __call__(self, wav):
        out = self.pipe({"raw": wav, "sampling_rate": SR},
                        generate_kwargs={"language": "french", "task": "transcribe", "num_beams": 1})
        return out["text"]


class Xlsr:
    def __init__(self, ident):
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
        self.proc = Wav2Vec2Processor.from_pretrained(ident)
        self.model = Wav2Vec2ForCTC.from_pretrained(ident).to(device()).eval()

    def __call__(self, wav):
        import torch
        with torch.no_grad():
            x = self.proc(wav, sampling_rate=SR, return_tensors="pt").input_values.to(device())
            ids = self.model(x).logits.argmax(-1)
        return self.proc.batch_decode(ids)[0]


class SB:
    def __init__(self, ident):
        try:
            from speechbrain.inference.ASR import EncoderASR
        except ImportError:
            from speechbrain.pretrained import EncoderASR
        self.asr = EncoderASR.from_hparams(source=ident, savedir="pretrained_models/sb_fr",
                                           run_opts={"device": device()})

    def __call__(self, wav):
        import torch
        out = self.asr.transcribe_batch(torch.tensor(wav).unsqueeze(0), torch.tensor([1.0]))[0][0]
        return out if isinstance(out, str) else " ".join(out)


_KINDS = {"whisper": Whisper, "xlsr": Xlsr, "sb": SB}


def get_model(name):
    """Возвращает загруженную модель; в памяти хранится только последняя."""
    if name not in _CACHE:
        _CACHE.clear()
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        kind, ident = MODELS[name]
        _CACHE[name] = _KINDS[kind](ident)
    return _CACHE[name]


def transcribe(model, wav):
    return model(wav)
