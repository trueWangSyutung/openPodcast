import argparse
import sys
import os
from pathlib import Path

from .config import load_config
from .pipeline import PodcastPipeline


def read_document(file_path: str) -> str:
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def main():
    parser = argparse.ArgumentParser(description="播客生成器：文档分析 + Mimo TTS + MiniMax BGM")
    parser.add_argument("--input", "-i", help="输入文档路径（.txt 或 .md），与 --topic 二选一")
    parser.add_argument("--topic", "-t", help="播客话题描述，直接生成脚本，与 --input 二选一")
    parser.add_argument("--output", "-o", help="输出目录")
    parser.add_argument("--mode", choices=["single", "double"], default="single", help="播客模式：单人/双人")
    parser.add_argument(
        "--tone",
        choices=["professional", "casual", "storytelling"],
        default="professional",
        help="风格基调：专业/轻松/叙事",
    )
    parser.add_argument("--duration", type=int, default=10, help="目标时长（分钟）")
    parser.add_argument("--language", choices=["zh", "en"], default="zh", help="语言")
    parser.add_argument("--bgm-prompt", help="BGM风格描述")
    parser.add_argument("--voice-volume", type=float, help="人声音量 (0-1)")
    parser.add_argument("--bgm-volume", type=float, help="BGM音量 (0-1)")
    parser.add_argument("--no-bgm", action="store_true", help="不生成BGM，仅生成人声")
    parser.add_argument("--analyze-only", action="store_true", help="仅解析分段，不生成音频（仅用于 --input）")
    parser.add_argument("--host-voice", help="主持人音色")
    parser.add_argument("--guest-voice", help="嘉宾音色")
    parser.add_argument("--host-voice-sample", help="主持人音色样本文件路径（mp3/wav，<=10MB），启用音色复刻")
    parser.add_argument("--guest-voice-sample", help="嘉宾音色样本文件路径（mp3/wav，<=10MB），启用音色复刻")
    parser.add_argument("--web-search", action="store_true", help="启用联网搜索（仅用于 --topic）")
    parser.add_argument("--use-tone", action="store_true", help="启用语气分析（alpha 测试），对每段台词进行情绪风格分析")
    args = parser.parse_args()

    if not args.input and not args.topic:
        parser.error("必须指定 --input 或 --topic（二选一）")
    if args.input and args.topic:
        parser.error("--input 和 --topic 不能同时使用")

    config = load_config()

    if args.input and not os.path.exists(args.input):
        print(f"错误：输入文件不存在: {args.input}")
        sys.exit(1)

    print("=" * 60)
    print("📻 PodcastGen - 播客生成器")
    print("=" * 60)

    document = None
    topic = None

    if args.input:
        document = read_document(args.input)
        print(f"📄 读取文档: {args.input}")
        print(f"   字数: {len(document)}")
    elif args.topic:
        topic = args.topic
        print(f"🎯 话题: {topic[:60]}{'...' if len(topic) > 60 else ''}")

    pipeline = PodcastPipeline(config)

    result = pipeline.run(
        document=document,
        topic=topic,
        output_dir=args.output,
        mode=args.mode,
        tone=args.tone,
        duration_min=args.duration,
        language=args.language,
        bgm_prompt=args.bgm_prompt,
        voice_volume=args.voice_volume,
        bgm_volume=args.bgm_volume,
        no_bgm=args.no_bgm,
        analyze_only=args.analyze_only,
        host_voice=args.host_voice,
        guest_voice=args.guest_voice,
        host_voice_sample=args.host_voice_sample,
        guest_voice_sample=args.guest_voice_sample,
        web_search=args.web_search,
        use_tone=args.use_tone,
    )

    print(f"\n{'=' * 60}")
    print(f"✅ 完成！")
    print(f"{'=' * 60}")
    print(f"📁 输出目录: {result['output_dir']}")
    for name, path in result.get("files", {}).items():
        print(f"   {name}: {path}")


if __name__ == "__main__":
    main()
