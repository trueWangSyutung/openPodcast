import struct
import numpy as np

from .config import AudioConfig


class AudioMixer:
    def __init__(self, config: AudioConfig):
        self.config = config
        self.sample_rate = config.sample_rate

    def mix(
        self,
        voice_data: np.ndarray,
        bgm_data: np.ndarray,
        voice_volume: float = None,
        bgm_volume: float = None,
    ) -> np.ndarray:
        v_vol = voice_volume if voice_volume is not None else self.config.voice_volume
        b_vol = bgm_volume if bgm_volume is not None else self.config.bgm_volume

        max_len = max(len(voice_data), len(bgm_data))

        if len(voice_data) < max_len:
            padding = np.zeros(max_len - len(voice_data), dtype=np.float32)
            voice_padded = np.concatenate([voice_data, padding])
        else:
            voice_padded = voice_data[:max_len]

        if len(bgm_data) < max_len:
            padding = np.zeros(max_len - len(bgm_data), dtype=np.float32)
            bgm_padded = np.concatenate([bgm_data, padding])
        else:
            bgm_padded = bgm_data[:max_len]

        mixed = voice_padded * v_vol + bgm_padded * b_vol

        max_amp = np.max(np.abs(mixed))
        if max_amp > 1.0:
            mixed = mixed / max_amp * 0.95

        return mixed.astype(np.float32)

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

    def get_duration(self, float_data: np.ndarray) -> float:
        return len(float_data) / self.sample_rate

    def _float_to_pcm16(self, float_data: np.ndarray) -> bytes:
        clipped = np.clip(float_data, -1.0, 1.0)
        int_data = (clipped * 32767.0).astype(np.int16)
        return int_data.tobytes()

    def normalize(self, audio_data: np.ndarray, target_peak: float = 0.95) -> np.ndarray:
        peak = np.max(np.abs(audio_data))
        if peak == 0:
            return audio_data
        return (audio_data / peak * target_peak).astype(np.float32)

    def extract_waveform(self, audio_data: np.ndarray, num_points: int = 200) -> list:
        if len(audio_data) <= num_points:
            return audio_data.tolist()

        chunk_size = len(audio_data) // num_points
        waveform = []
        for i in range(num_points):
            chunk = audio_data[i * chunk_size : (i + 1) * chunk_size]
            waveform.append(float(np.mean(np.abs(chunk))))

        return waveform
