"""PodcastGen - 文档播客生成工具。

基于 Mimo LLM 分析文档内容，使用 Mimo TTS 生成语音，
MiniMax Music 2.6 生成背景音乐，最终合成完整播客音频。
"""

from .config import (
    Config,
    MimoLLMConfig,
    MimoTTSConfig,
    MiniMaxMusicConfig,
    AudioConfig,
    PodcastConfig,
    AppConfig,
    load_config,
)
from .analyzer import DocumentAnalyzer
from .tts import TTSSynthesizer
from .bgm import BGMGenerator
from .mixer import AudioMixer
from .pipeline import PodcastPipeline

__version__ = "0.1.4"
__all__ = [
    "__version__",
    "Config",
    "MimoLLMConfig",
    "MimoTTSConfig",
    "MiniMaxMusicConfig",
    "AudioConfig",
    "PodcastConfig",
    "AppConfig",
    "load_config",
    "DocumentAnalyzer",
    "TTSSynthesizer",
    "BGMGenerator",
    "AudioMixer",
    "PodcastPipeline",
]
