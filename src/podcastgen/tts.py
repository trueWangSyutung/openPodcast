import struct
import base64
import os
import re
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

        duration = self._get_audio_duration(file_path)
        if duration > 30:
            raise ValueError(f"音频样本时长不能超过30秒，当前文件: {file_path} ({duration:.1f}秒)")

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
        sub_segments = self._parse_audio_tags(text)

        voice_sample = self.config.host_voice_sample if role == "Host" else self.config.guest_voice_sample
        base64_voice = ""
        if voice_sample:
            base64_voice = self._load_voice_sample(voice_sample)

        audio_chunks = []
        for sub_seg in sub_segments:
            sub_text = sub_seg["text"]
            if not sub_text.strip():
                if sub_seg["style"]:
                    silence = self._generate_silence(0.2)
                    audio_chunks.append(silence)
                continue

            sub_style = sub_seg["style"]
            if style:
                sub_style = f"{style}, {sub_style}" if sub_style else style

            try:
                if base64_voice:
                    try:
                        audio = self._synthesize_with_voiceclone(sub_text, base64_voice, sub_style)
                    except Exception as e:
                        print(f"  音色复刻失败，回退到普通TTS: {str(e)}")
                        audio = self._synthesize_normal(sub_text, role, sub_style)
                else:
                    audio = self._synthesize_normal(sub_text, role, sub_style)
                audio_chunks.append(audio)
            except Exception as e:
                print(f"  子段合成失败，跳过: {str(e)}")
                continue

        if not audio_chunks:
            raise ValueError("所有子段均合成失败")

        return np.concatenate(audio_chunks)

    def _synthesize_normal(self, text: str, role: str, style: str = "") -> np.ndarray:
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

    def _parse_audio_tags(self, text: str) -> list:
        pattern = r'[（(]([^（）()]+)[）)]'
        segments = []
        last_end = 0
        current_style = ""

        for match in re.finditer(pattern, text):
            start, end = match.span()
            tag_content = match.group(1).strip()

            if start > last_end:
                prefix_text = text[last_end:start]
                if prefix_text.strip():
                    segments.append({"text": prefix_text, "style": current_style})
                elif segments:
                    pass

            current_style = tag_content

            last_end = end

        if last_end < len(text):
            remaining = text[last_end:]
            if remaining.strip():
                segments.append({"text": remaining, "style": current_style})

        if not segments:
            segments.append({"text": text, "style": ""})

        return segments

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
        audio_data, _ = self.synthesize_segments_with_timestamps(segments, progress_callback)
        return audio_data

    def synthesize_segments_with_timestamps(self, segments: list, progress_callback=None) -> tuple:
        all_chunks = []
        timestamps = []
        total = len(segments)
        current_time = 0.0

        for idx, seg in enumerate(segments):
            role = seg.get("role", "Host")
            text = seg.get("text", "")
            if not text.strip():
                continue

            seg_tone = seg.get("tone", "")
            style = seg_tone or self.config.style

            if progress_callback:
                progress_callback(idx + 1, total, f"合成中 ({idx+1}/{total}): {role}")

            tone_preview = f" [{seg_tone[:15]}...]" if seg_tone else ""
            print(f"  [{idx+1}/{total}] 合成 {role}{tone_preview}: {text[:30]}...")

            try:
                audio = self.synthesize_segment(text, role, style)
                duration = len(audio) / self.sample_rate

                timestamps.append({
                    "start_time": current_time,
                    "end_time": current_time + duration,
                    "role": role,
                    "text": text,
                    "tone": seg_tone,
                })

                all_chunks.append(audio)
                current_time += duration

                silence = self._generate_silence(0.35)
                all_chunks.append(silence)
                current_time += 0.35

            except Exception as e:
                print(f"  跳过失败的段落: {str(e)}")
                continue

        if not all_chunks:
            raise ValueError("所有段落均合成失败")

        return np.concatenate(all_chunks), timestamps

    def generate_lrc(self, timestamps: list, title: str = "") -> str:
        lines = []
        if title:
            lines.append(f"[ti:{title}]")
            lines.append("[ar:PodcastGen]")
            lines.append("[al:Podcast]")
            lines.append("")

        for ts in timestamps:
            start_sec = ts["start_time"]
            text = ts.get("text", "")
            role = ts.get("role", "Host")

            minutes = int(start_sec // 60)
            seconds = start_sec % 60
            time_tag = f"[{minutes:02d}:{seconds:05.2f}]"

            display_text = f"[{role}] {text}" if role != "Host" else text
            lines.append(f"{time_tag}{display_text}")

        return "\n".join(lines)

    def save_lrc(self, timestamps: list, output_path: str, title: str = ""):
        lrc_content = self.generate_lrc(timestamps, title)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(lrc_content)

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

    def _get_audio_duration(self, file_path: str) -> float:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".wav":
            return self._get_wav_duration(file_path)
        elif ext in (".mp3", ".mpeg"):
            return self._get_mp3_duration(file_path)
        else:
            return 0.0

    def _get_wav_duration(self, file_path: str) -> float:
        try:
            with open(file_path, "rb") as f:
                f.seek(28)
                sample_rate_data = f.read(4)
                if len(sample_rate_data) < 4:
                    return 0.0
                sample_rate = struct.unpack("<I", sample_rate_data)[0]
                f.seek(40)
                data_size_data = f.read(4)
                if len(data_size_data) < 4:
                    return 0.0
                data_size = struct.unpack("<I", data_size_data)[0]
                duration = data_size / (sample_rate * 2)
                return duration
        except Exception:
            return 0.0

    def _get_mp3_duration(self, file_path: str) -> float:
        try:
            with open(file_path, "rb") as f:
                f.seek(-128, 2)
                data = f.read(128)
                if data[:3] == b"TAG":
                    return 0.0
            with open(file_path, "rb") as f:
                bitrates = {
                    1: {3: 32, 4: 64, 5: 96, 6: 128, 7: 160, 8: 192, 9: 224, 10: 256, 11: 288, 12: 320, 13: 352},
                    2: {3: 8, 4: 16, 5: 24, 6: 32, 7: 40, 8: 48, 9: 56, 10: 64, 11: 80, 12: 96, 13: 112},
                    3: {3: 0, 4: 8, 5: 16, 6: 24, 7: 32, 8: 40, 9: 48, 10: 56, 11: 64, 12: 80, 13: 96},
                }
                sample_rates = {0: 44100, 1: 48000, 2: 32000}
                duration = 0
                byte_data = f.read()
                i = 0
                while i < len(byte_data) - 4:
                    if (byte_data[i] == 0xFF and byte_data[i+1] >= 0xF0):
                        header = byte_data[i:i+4]
                        version = (header[1] >> 3) & 0x03
                        layer = (header[1] >> 1) & 0x03
                        bitrate_idx = (header[2] >> 4) & 0x0F
                        sr_idx = (header[2] >> 2) & 0x03
                        if version != 1 and layer == 1 and bitrate_idx >= 3 and bitrate_idx <= 13:
                            bitrate = bitrates.get(version, {}).get(bitrate_idx, 128) * 1000
                            sample_rate = sample_rates.get(sr_idx, 44100)
                            frame_size = ((144 * bitrate) // sample_rate) + ((header[2] & 0x01) << 1)
                            duration += frame_size / bitrate
                            i += frame_size
                        else:
                            i += 1
                    else:
                        i += 1
                return duration
        except Exception:
            return 0.0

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
