import struct
import base64
import numpy as np
import requests

from .config import MiniMaxMusicConfig


class BGMGenerator:
    def __init__(self, config: MiniMaxMusicConfig):
        if not config.api_key:
            raise ValueError("MINIMAX_API_KEY 未配置")

        self.config = config
        self.sample_rate = 44100

    def generate_bgm(self, prompt: str, duration_sec: int = 60) -> np.ndarray:
        url = f"{self.config.base_url.rstrip('/')}/music_generation"

        payload = {
            "model": self.config.model,
            "prompt": prompt,
            "lyrics": "",
            "is_instrumental": True,
            "audio_setting": {
                "sample_rate": 44100,
                "bitrate": 256000,
                "format": "wav",
            },
        }

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        print(f"  正在生成BGM... prompt: {prompt[:50]}...")

        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=300)
            resp.raise_for_status()
            data = resp.json()

            if data.get("base_resp", {}).get("status_code", 0) != 0:
                raise ValueError(
                    f"BGM生成失败: {data.get('base_resp', {}).get('status_msg', '未知错误')}"
                )

            data_wrapper = data.get("data", data)
            audio_data = data_wrapper.get("audio")
            if not audio_data:
                import json
                raw_str = json.dumps(data, ensure_ascii=False, indent=2)
                if len(raw_str) > 1000:
                    raw_str = raw_str[:1000] + "..."
                raise ValueError(f"返回数据中没有audio字段。完整响应: {raw_str}")

            if isinstance(audio_data, dict) and "data" in audio_data:
                wav_bytes = bytes.fromhex(audio_data["data"])
            elif isinstance(audio_data, str):
                # MiniMax API 返回的是 hex 编码，不是 base64
                try:
                    wav_bytes = bytes.fromhex(audio_data)
                except ValueError:
                    # 回退尝试 base64 解码
                    wav_bytes = base64.b64decode(audio_data)
            else:
                raise ValueError(f"未知的audio格式: {type(audio_data)}")

            float_data = self._wav_bytes_to_float(wav_bytes)
            return float_data

        except requests.exceptions.RequestException as e:
            raise ValueError(f"BGM网络请求失败: {str(e)}")

    def _wav_bytes_to_float(self, wav_bytes: bytes) -> np.ndarray:
        if len(wav_bytes) < 44:
            raise ValueError(f"WAV数据太小（{len(wav_bytes)}字节），可能无效")

        if wav_bytes[:4] != b"RIFF":
            raise ValueError(f"不是有效的WAV文件，前4字节: {wav_bytes[:10]}")

        data_start = wav_bytes.find(b"data")
        if data_start == -1:
            raise ValueError("WAV文件中找不到data块")

        data_size = struct.unpack("<I", wav_bytes[data_start + 4 : data_start + 8])[0]
        pcm_data = wav_bytes[data_start + 8 : data_start + 8 + data_size]

        fmt_start = wav_bytes.find(b"fmt ")
        if fmt_start == -1:
            sample_rate = self.sample_rate
            bits = 16
            n_channels = 1
        else:
            fmt_data = wav_bytes[fmt_start + 8 : fmt_start + 24]
            bits = struct.unpack("<H", fmt_data[14:16])[0]
            sample_rate = struct.unpack("<I", fmt_data[4:8])[0]
            n_channels = struct.unpack("<H", fmt_data[10:12])[0]

        if bits == 16:
            arr = np.frombuffer(pcm_data, dtype=np.int16)
        elif bits == 32:
            arr = np.frombuffer(pcm_data, dtype=np.int32)
        else:
            raise ValueError(f"不支持的位深: {bits}")

        float_data = arr.astype(np.float32) / (2 ** (bits - 1))

        if n_channels > 1:
            float_data = float_data.reshape(-1, n_channels).mean(axis=1)

        if sample_rate != self.sample_rate:
            float_data = self._resample(float_data, sample_rate, self.sample_rate)

        return float_data

    def _resample(self, data: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
        duration = len(data) / orig_rate
        target_len = int(duration * target_rate)

        orig_indices = np.linspace(0, len(data) - 1, len(data))
        target_indices = np.linspace(0, len(data) - 1, target_len)

        resampled = np.interp(target_indices, orig_indices, data)
        return resampled.astype(np.float32)

    def loop_bgm(self, bgm_data: np.ndarray, target_duration_sec: float, crossfade_sec: float = 2.0) -> np.ndarray:
        target_samples = int(target_duration_sec * self.sample_rate)

        if len(bgm_data) >= target_samples:
            return bgm_data[:target_samples]

        crossfade_samples = int(crossfade_sec * self.sample_rate)

        loop_data = bgm_data.copy()

        while len(loop_data) < target_samples + crossfade_samples:
            next_loop = bgm_data.copy()

            fade_out = np.linspace(1.0, 0.0, crossfade_samples, dtype=np.float32)
            fade_in = np.linspace(0.0, 1.0, crossfade_samples, dtype=np.float32)

            loop_tail = loop_data[-crossfade_samples:] * fade_out
            next_head = next_loop[:crossfade_samples] * fade_in
            crossfaded = loop_tail + next_head

            loop_data = np.concatenate(
                [
                    loop_data[:-crossfade_samples],
                    crossfaded,
                    next_loop[crossfade_samples:],
                ]
            )

        return loop_data[:target_samples]

    def apply_fade(self, audio_data: np.ndarray, fade_in_sec: float = 1.0, fade_out_sec: float = 1.0) -> np.ndarray:
        result = audio_data.copy()
        fade_in_samples = int(fade_in_sec * self.sample_rate)
        fade_out_samples = int(fade_out_sec * self.sample_rate)

        if fade_in_samples > 0 and len(result) > fade_in_samples:
            fade_in = np.linspace(0.0, 1.0, fade_in_samples, dtype=np.float32)
            result[:fade_in_samples] *= fade_in

        if fade_out_samples > 0 and len(result) > fade_out_samples:
            fade_out = np.linspace(1.0, 0.0, fade_out_samples, dtype=np.float32)
            result[-fade_out_samples:] *= fade_out

        return result
