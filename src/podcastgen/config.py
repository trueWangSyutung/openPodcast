import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class MimoLLMConfig:
    api_key: str = ""
    base_url: str = "https://api.xiaomimimo.com/v1"
    model: str = "mimo-v2.5-pro"
    temperature: float = 0.7
    max_completion_tokens: int = 4096
    top_p: float = 0.95


@dataclass
class MimoTTSConfig:
    api_key: str = ""
    base_url: str = "https://api.xiaomimimo.com/v1"
    model: str = "mimo-v2.5-tts"
    host_voice: str = "冰糖"
    guest_voice: str = "苏打"
    style: str = ""
    voiceclone_model: str = "mimo-v2.5-tts-voiceclone"
    host_voice_sample: str = ""
    guest_voice_sample: str = ""


@dataclass
class MiniMaxMusicConfig:
    api_key: str = ""
    base_url: str = "https://api.minimaxi.com/v1"
    model: str = "music-2.6"
    default_prompt: str = "ambient, chill, lo-fi background music"


@dataclass
class AudioConfig:
    sample_rate: int = 24000
    voice_volume: float = 1.0
    bgm_volume: float = 0.3
    output_format: str = "wav"


@dataclass
class PodcastConfig:
    mode: str = "single"
    duration_min: int = 10
    tone: str = "professional"
    language: str = "zh"
    risk_monitor: bool = True
    web_search: bool = False


@dataclass
class AppConfig:
    output_dir: str = "./output"
    language: str = "zh"


@dataclass
class Config:
    mimo_llm: MimoLLMConfig = field(default_factory=MimoLLMConfig)
    mimo_tts: MimoTTSConfig = field(default_factory=MimoTTSConfig)
    minimax_music: MiniMaxMusicConfig = field(default_factory=MiniMaxMusicConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    podcast: PodcastConfig = field(default_factory=PodcastConfig)
    app: AppConfig = field(default_factory=AppConfig)


def load_config() -> Config:
    cfg = Config()

    cfg.mimo_llm.api_key = os.environ.get("MIMO_API_KEY", "")
    cfg.mimo_tts.api_key = os.environ.get("MIMO_API_KEY", "")
    cfg.minimax_music.api_key = os.environ.get("MINIMAX_API_KEY", "")

    llm_base = os.environ.get("MIMO_BASE_URL", "")
    if llm_base:
        cfg.mimo_llm.base_url = llm_base
        cfg.mimo_tts.base_url = llm_base

    minimax_base = os.environ.get("MINIMAX_BASE_URL", "")
    if minimax_base:
        cfg.minimax_music.base_url = minimax_base

    return cfg
