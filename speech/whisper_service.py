import os
import tempfile
import threading
from pathlib import Path

from faster_whisper import WhisperModel


class WhisperService:
    def __init__(self):
        self.model_name = os.getenv("WHISPER_MODEL", "small")
        self.device = os.getenv("WHISPER_DEVICE", "cpu")
        self.compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
        self._model = None
        self._lock = threading.Lock()

    def _load_model(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    self._model = WhisperModel(
                        self.model_name,
                        device=self.device,
                        compute_type=self.compute_type,
                    )
        return self._model

    def transcribe(self, audio_bytes, language=None):
        if not audio_bytes:
            raise ValueError("Empty audio chunk")
        if len(audio_bytes) > 8 * 1024 * 1024:
            raise ValueError("Audio chunk exceeds the 8 MB limit")

        suffix = ".webm"
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
                temp.write(audio_bytes)
                temp_path = temp.name

            model = self._load_model()
            language_code = None if not language or language == "auto" else language
            segments, info = model.transcribe(
                temp_path,
                language=language_code,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                beam_size=5,
                best_of=1,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
            return {
                "text": text,
                "language": info.language or "unknown",
                "language_probability": float(info.language_probability or 0),
            }
        except Exception as exc:
            raise RuntimeError(f"Speech recognition failed: {exc}") from exc
        finally:
            if temp_path:
                Path(temp_path).unlink(missing_ok=True)


_service = None
_service_lock = threading.Lock()


def get_whisper_service():
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                _service = WhisperService()
    return _service
