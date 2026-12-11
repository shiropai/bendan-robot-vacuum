"""語音輸入：瀏覽器錄音 → Whisper 語音轉文字 → 清理 → 當成玩家指令。

只有在「安全來源」（https 或 localhost）瀏覽器才給麥克風；課程 JupyterHub 是 http，所以這個功能要在自己電腦上跑
（見 docs/voice_input.md）。
"""
from .audio import Clip, decode_wav, make_wav
from .stt import (INITIAL_PROMPT, STATE, APIBackend, FakeBackend, Transcript, connect_stt, stt_label,
                  transcribe)
from .textfix import clean_transcript
from .tts import (DEFAULT_VOICE, EMO_PROSODY, TTS_STATE, EdgeTTSBackend, FakeTTSBackend, OpenAITTSBackend,
                  TTSResult, benchmark_tts, clean_tts_text, connect_tts, is_echo_transcript, prewarm,
                  synthesize, tts_label)

__all__ = ["APIBackend", "Clip", "DEFAULT_VOICE", "EMO_PROSODY", "EdgeTTSBackend", "FakeBackend",
           "FakeTTSBackend", "INITIAL_PROMPT", "OpenAITTSBackend", "STATE", "TTSResult", "TTS_STATE",
           "Transcript", "benchmark_tts", "clean_transcript", "clean_tts_text", "connect_stt",
           "connect_tts", "decode_wav", "is_echo_transcript", "make_wav", "prewarm", "stt_label",
           "synthesize", "transcribe", "tts_label"]
