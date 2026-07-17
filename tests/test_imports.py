import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from podcastgen import (
    __version__,
    DocumentAnalyzer,
    TTSSynthesizer,
    BGMGenerator,
    AudioMixer,
    PodcastPipeline,
    load_config,
)


def test_version():
    assert isinstance(__version__, str)
    parts = __version__.split(".")
    assert len(parts) >= 3
    assert all(p.isdigit() for p in parts[:3])


def test_load_config():
    cfg = load_config()
    assert cfg is not None
    assert cfg.mimo_llm.base_url == "https://api.xiaomimimo.com/v1"
    assert cfg.audio.sample_rate == 24000


def test_module_imports():
    assert DocumentAnalyzer is not None
    assert TTSSynthesizer is not None
    assert BGMGenerator is not None
    assert AudioMixer is not None
    assert PodcastPipeline is not None
