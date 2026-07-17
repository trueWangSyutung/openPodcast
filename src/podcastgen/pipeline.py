import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

import numpy as np

from .config import Config, load_config
from .analyzer import DocumentAnalyzer
from .tts import TTSSynthesizer
from .bgm import BGMGenerator
from .mixer import AudioMixer


class PodcastPipeline:
    def __init__(self, config: Config = None):
        self.config = config or load_config()
        self.analyzer = DocumentAnalyzer(self.config.mimo_llm)
        self.tts = TTSSynthesizer(self.config.mimo_tts)
        self.bgm_gen = BGMGenerator(self.config.minimax_music)
        self.mixer = AudioMixer(self.config.audio)

    def analyze(self, document: str, options: dict = None) -> dict:
        return self.analyzer.analyze_document(document, options)

    def generate_script_from_document(self, document: str, analysis: dict, options: dict = None) -> dict:
        return self.analyzer.generate_full_script(document, analysis, options)

    def generate_script_from_topic(self, topic: str, options: dict = None) -> dict:
        return self.analyzer.generate_podcast_script_from_topic(topic, options)

    def synthesize_voice(self, script_text: str, progress_cb: Callable = None, use_tone: bool = False) -> tuple:
        segments = self.analyzer.parse_script_segments(script_text)
        if use_tone:
            print("  正在进行语气分析（alpha 测试）...")
            segments = self.analyzer.analyze_segments_tone(segments)
        return self.tts.synthesize_segments_with_timestamps(segments, progress_callback=progress_cb)

    def generate_bgm(self, prompt: str, duration_sec: int = 60) -> np.ndarray:
        return self.bgm_gen.generate_bgm(prompt, duration_sec=duration_sec)

    def mix_audio(
        self,
        voice_data: np.ndarray,
        bgm_data: np.ndarray,
        voice_volume: float = None,
        bgm_volume: float = None,
    ) -> np.ndarray:
        mixed = self.mixer.mix(voice_data, bgm_data, voice_volume, bgm_volume)
        return self.mixer.normalize(mixed)

    def run(
        self,
        document: str = None,
        topic: str = None,
        output_dir: str = None,
        mode: str = "single",
        tone: str = "professional",
        duration_min: int = 10,
        language: str = "zh",
        bgm_prompt: str = None,
        voice_volume: float = None,
        bgm_volume: float = None,
        no_bgm: bool = False,
        analyze_only: bool = False,
        host_voice: str = None,
        guest_voice: str = None,
        host_voice_sample: str = None,
        guest_voice_sample: str = None,
        web_search: bool = False,
        use_tone: bool = False,
    ) -> dict:
        if not document and not topic:
            raise ValueError("必须提供 document 或 topic 参数（二选一）")

        options = {
            "mode": mode,
            "tone": tone,
            "language": language,
            "duration_min": duration_min,
            "web_search": web_search,
        }

        if host_voice:
            self.config.mimo_tts.host_voice = host_voice
            self.tts.config.host_voice = host_voice
        if guest_voice:
            self.config.mimo_tts.guest_voice = guest_voice
            self.tts.config.guest_voice = guest_voice
        if host_voice_sample:
            self.config.mimo_tts.host_voice_sample = host_voice_sample
            self.tts.config.host_voice_sample = host_voice_sample
        if guest_voice_sample:
            self.config.mimo_tts.guest_voice_sample = guest_voice_sample
            self.tts.config.guest_voice_sample = guest_voice_sample

        out_dir = Path(output_dir) if output_dir else Path(self.config.app.output_dir)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = out_dir / f"podcast_{timestamp}"
        run_dir.mkdir(parents=True, exist_ok=True)

        result = {
            "output_dir": str(run_dir),
            "metadata": {},
            "files": {},
        }

        full_script = None
        title = ""
        bgm_style_hint = ""

        if topic:
            print("[1/4] 根据话题生成脚本...")
            script_result = self.generate_script_from_topic(topic, options)
            full_script = script_result["script"]
            title = script_result.get("title", topic[:50])

            script_path = run_dir / "script.txt"
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(full_script)
            result["files"]["script"] = str(script_path)

            metadata_script = {
                "title": title,
                "topic": topic,
                "mode": mode,
                "tone": tone,
                "duration_min": duration_min,
                "language": language,
                "web_search": web_search,
            }
            metadata_script_path = run_dir / "script_metadata.json"
            with open(metadata_script_path, "w", encoding="utf-8") as f:
                json.dump(metadata_script, f, ensure_ascii=False, indent=2)
            result["files"]["script_metadata"] = str(metadata_script_path)

        elif document:
            print("[1/4] 解析播客内容...")
            full_script = document
            title = self._extract_title_from_document(document)

            script_path = run_dir / "script.txt"
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(full_script)
            result["files"]["script"] = str(script_path)

            segments = self.analyzer.parse_script_segments(full_script)
            roles = sorted(set(s["role"] for s in segments))
            print(f"  共解析 {len(segments)} 段，角色: {', '.join(roles)}")

            if analyze_only:
                result["metadata"] = {
                    "title": title,
                    "segments_count": len(segments),
                    "mode": mode,
                    "roles": roles,
                }
                return result

        print("[2/4] TTS合成...")
        voice_data, timestamps = self.synthesize_voice(full_script, use_tone=use_tone)

        voice_path = run_dir / "voice.wav"
        self.tts.save_wav(voice_data, str(voice_path))
        result["files"]["voice"] = str(voice_path)

        lrc_path = run_dir / "podcast.lrc"
        self.tts.save_lrc(timestamps, str(lrc_path), title)
        result["files"]["lrc"] = str(lrc_path)

        voice_duration = len(voice_data) / self.tts.sample_rate

        if no_bgm:
            final_path = run_dir / "podcast_final.wav"
            self.mixer.save_wav(voice_data, str(final_path))
            result["files"]["final"] = str(final_path)
            result["metadata"] = {
                "title": title,
                "duration_sec": round(voice_duration, 2),
                "mode": mode,
                "tone": tone,
                "segments_count": len(timestamps),
            }
            return result

        print("[3/4] 生成BGM...")
        bgm_style = bgm_prompt or bgm_style_hint or self.config.minimax_music.default_prompt

        try:
            bgm_data = self.generate_bgm(bgm_style, duration_sec=int(voice_duration) + 10)
            bgm_data = self.bgm_gen.loop_bgm(bgm_data, voice_duration + 2)
            bgm_data = self.bgm_gen.apply_fade(bgm_data, fade_in_sec=2.0, fade_out_sec=3.0)

            # 将 BGM 重采样到与 voice 相同的采样率
            bgm_sr = self.bgm_gen.sample_rate
            voice_sr = self.tts.sample_rate
            if bgm_sr != voice_sr:
                bgm_data = self.bgm_gen._resample(bgm_data, bgm_sr, voice_sr)

            bgm_path = run_dir / "bgm.wav"
            self.mixer.save_wav(bgm_data, str(bgm_path))
            result["files"]["bgm"] = str(bgm_path)

            print("[4/4] 混音合成...")
            mixed = self.mix_audio(voice_data, bgm_data, voice_volume, bgm_volume)

            final_path = run_dir / "podcast_final.wav"
            self.mixer.save_wav(mixed, str(final_path))
            result["files"]["final"] = str(final_path)
            result["metadata"] = {
                "title": title,
                "duration_sec": round(voice_duration, 2),
                "mode": mode,
                "tone": tone,
                "bgm_prompt": bgm_style,
                "segments_count": len(timestamps),
            }

        except Exception as e:
            print(f"  BGM生成失败，使用纯人声: {str(e)}")
            final_path = run_dir / "podcast_final.wav"
            self.mixer.save_wav(voice_data, str(final_path))
            result["files"]["final"] = str(final_path)
            result["metadata"] = {
                "title": title,
                "duration_sec": round(voice_duration, 2),
                "mode": mode,
                "tone": tone,
                "bgm_error": str(e),
                "segments_count": len(timestamps),
            }

        metadata_path = run_dir / "metadata.json"
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        result["files"]["metadata"] = str(metadata_path)

        return result

    def _extract_title_from_document(self, document: str) -> str:
        role_pattern = r"^\[(Host|Guest|主持人|嘉宾)\]\s*[:：]?\s*"
        for line in document.split("\n"):
            line = line.strip()
            if not line:
                continue
            line = re.sub(role_pattern, "", line, flags=re.IGNORECASE)
            if line:
                return line[:50]
        return "Podcast"
