import struct
import base64
import os
import mimetypes
import numpy as np
from openai import OpenAI

from .config import MimoTTSConfig


class TTSSynthesizer:
    def __init__(self, config: MimoTTSConfig):
        if not config.api_key:
            raise ValueError("MIMO_API_KEY 未配置")

        self.client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
        )
        self.config = config
        self.sample_rate = 24000

    def _load_voice_sample(self, file_path: str) -> str:
        if not file_path or not os.path.exists(file_path):
            return ""

        file_size = os.path.getsize(file_path)
        if file_size > 10 * 1024 * 1024:
            raise ValueError(f"音频样本文件大小不能超过 10MB，当前文件: {file_path} ({file_size/1024/1024:.2f}MB)")

        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type is None:
            ext = os.path.splitext(file_path)[1].lower()
            if ext in (".mp3", ".mpeg"):
                mime_type = "audio/mpeg"
            elif ext in (".wav", ".wave"):
                mime_type = "audio/wav"
            else:
                raise ValueError(f"不支持的音频格式: {ext}")

        with open(file_path, "rb") as f:
            voice_bytes = f.read()

        voice_base64 = base64.b64encode(voice_bytes).decode("utf-8")
        return f"data:{mime_type};base64,{voice_base64}"

    def synthesize_segment(self, text: str, role: str = "Host", style: str = "") -> np.ndarray:
        voice_sample = self.config.host_voice_sample if role == "Host" else self.config.guest_voice_sample

        if voice_sample:
            base64_voice = self._load_voice_sample(voice_sample)
            if base64_voice:
                try:
                    return self._synthesize_with_voiceclone(text, base64_voice, style)
                except Exception as e:
                    print(f"  音色复刻失败，回退到普通TTS: {str(e)}")

        voice = self.config.host_voice if role == "Host" else self.config.guest_voice

        messages = []
        if style:
            messages.append({"role": "user", "content": style})
        messages.append({"role": "assistant", "content": text})

        try:
            completion = self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                audio={"format": "pcm16", "voice": voice},
                stream=True,
            )

            pcm_bytes = bytearray()
            for chunk in completion:
                if not chunk.choices or len(chunk.choices) == 0:
                    continue
                delta = chunk.choices[0].delta
                audio_data = getattr(delta, "audio", None)
                if audio_data and isinstance(audio_data, dict) and "data" in audio_data:
                    raw = base64.b64decode(audio_data["data"])
                    pcm_bytes.extend(raw)

            if len(pcm_bytes) == 0:
                raise ValueError("未生成音频数据")

            float_data = self._pcm16_to_float(bytes(pcm_bytes))
            return float_data

        except Exception as e:
            print(f"  TTS 合成失败: {str(e)}")
            raise

    def _synthesize_with_voiceclone(self, text: str, voice_base64: str, style: str = "") -> np.ndarray:
        messages = []
        if style:
            messages.append({"role": "user", "content": style})
        else:
            messages.append({"role": "user", "content": ""})
        messages.append({"role": "assistant", "content": text})

        try:
            completion = self.client.chat.completions.create(
                model=self.config.voiceclone_model,
                messages=messages,
                audio={"format": "wav", "voice": voice_base64},
                stream=False,
            )

            message = completion.choices[0].message
            audio_attr = getattr(message, "audio", None)

            # 尝试多种方式提取音频数据
            audio_b64 = None
            if audio_attr:
                if isinstance(audio_attr, dict):
                    audio_b64 = audio_attr.get("data")
                elif hasattr(audio_attr, "data"):
                    audio_b64 = audio_attr.data

            if not audio_b64:
                # 调试：打印原始响应结构（限制长度）
                raw_msg = str(message)
                if len(raw_msg) > 500:
                    raw_msg = raw_msg[:500] + "..."
                raise ValueError(f"返回数据中没有音频数据。message: {raw_msg}")

            wav_bytes = base64.b64decode(audio_b64)
            float_data = self._wav_bytes_to_float(wav_bytes)
            return float_data

        except Exception as e:
            print(f"  音色复刻合成失败: {str(e)}")
            raise

    def _wav_bytes_to_float(self, wav_bytes: bytes) -> np.ndarray:
        if wav_bytes[:4] != b"RIFF":
            raise ValueError("不是有效的WAV文件")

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

    def synthesize_segments(self, segments: list, progress_callback=None) -> np.ndarray:
        all_chunks = []
        total = len(segments)

        for idx, seg in enumerate(segments):
            role = seg.get("role", "Host")
            text = seg.get("text", "")
            if not text.strip():
                continue

            if progress_callback:
                progress_callback(idx + 1, total, f"合成中 ({idx+1}/{total}): {role}")

            print(f"  [{idx+1}/{total}] 合成 {role}: {text[:30]}...")

            try:
                audio = self.synthesize_segment(text, role, self.config.style)
                all_chunks.append(audio)
                all_chunks.append(self._generate_silence(0.35))
            except Exception as e:
                print(f"  跳过失败的段落: {str(e)}")
                continue

        if not all_chunks:
            raise ValueError("所有段落均合成失败")

        return np.concatenate(all_chunks)

    def _pcm16_to_float(self, pcm_data: bytes) -> np.ndarray:
        if len(pcm_data) % 2 != 0:
            pcm_data = pcm_data[:-1]
        arr = np.frombuffer(pcm_data, dtype=np.int16)
        return arr.astype(np.float32) / 32768.0

    def _float_to_pcm16(self, float_data: np.ndarray) -> bytes:
        clipped = np.clip(float_data, -1.0, 1.0)
        int_data = (clipped * 32767.0).astype(np.int16)
        return int_data.tobytes()

    def _generate_silence(self, duration_sec: float) -> np.ndarray:
        num_samples = int(self.sample_rate * duration_sec)
        return np.zeros(num_samples, dtype=np.float32)

    def save_wav(self, float_data: np.ndarray, output_path: str):
        pcm_data = self._float_to_pcm16(float_data)
        num_samples = len(float_data)
        num_channels = 1
        sample_rate = self.sample_rate
        bits_per_sample = 16
        byte_rate = sample_rate * num_channels * bits_per_sample // 8
        block_align = num_channels * bits_per_sample // 8
        data_size = num_samples * num_channels * bits_per_sample // 8
        file_size = 36 + data_size

        with open(output_path, "wb") as f:
            f.write(b"RIFF")
            f.write(struct.pack("<I", file_size))
            f.write(b"WAVE")
            f.write(b"fmt ")
            f.write(struct.pack("<I", 16))
            f.write(struct.pack("<H", 1))
            f.write(struct.pack("<H", num_channels))
            f.write(struct.pack("<I", sample_rate))
            f.write(struct.pack("<I", byte_rate))
            f.write(struct.pack("<H", block_align))
            f.write(struct.pack("<H", bits_per_sample))
            f.write(b"data")
            f.write(struct.pack("<I", data_size))
            f.write(pcm_data)

    def read_wav(self, file_path: str) -> tuple:
        import wave
        with wave.open(file_path, "rb") as wf:
            n_channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()
            raw_data = wf.readframes(n_frames)

        if sample_width == 2:
            arr = np.frombuffer(raw_data, dtype=np.int16)
        elif sample_width == 4:
            arr = np.frombuffer(raw_data, dtype=np.int32)
        else:
            raise ValueError(f"不支持的采样位宽: {sample_width}")

        float_data = arr.astype(np.float32) / (2 ** (8 * sample_width - 1))

        if n_channels > 1:
            float_data = float_data.reshape(-1, n_channels).mean(axis=1)

        return float_data, sample_rate

    def get_duration(self, float_data: np.ndarray, sample_rate: int = None) -> float:
        sr = sample_rate or self.sample_rate
        return len(float_data) / sr
