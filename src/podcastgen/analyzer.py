import json
import re
from openai import OpenAI

from .config import MimoLLMConfig


class DocumentAnalyzer:
    def __init__(self, config: MimoLLMConfig):
        if not config.api_key:
            raise ValueError("MIMO_API_KEY 未配置")

        self.client = OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
        )
        self.config = config

    def generate_podcast_script_from_topic(self, topic: str, options: dict = None) -> dict:
        options = options or {}
        mode = options.get("mode", "single")
        tone = options.get("tone", "professional")
        language = options.get("language", "zh")
        duration_min = options.get("duration_min", 10)
        web_search = options.get("web_search", False)

        tone_descriptions = {
            "professional": "专业深度风格：严谨分析，数据驱动，逻辑清晰，适合知识分享",
            "casual": "轻松闲聊风格：像朋友对话一样自然，通俗易懂，幽默风趣",
            "storytelling": "叙事故事风格：故事化表达，引人入胜，注重情节和情感",
        }
        tone_desc = tone_descriptions.get(tone, tone_descriptions["professional"])

        role_instruction = (
            "Only use [Host] role for monologue. Format: [Host]: text"
            if mode == "single"
            else "Use [Host] and [Guest] roles for dialogue. Format: [Host]: text or [Guest]: text"
        )

        language_instruction = {
            "zh": "使用中文输出，语言要符合中文播客的表达习惯",
            "en": "使用英文输出，语言要符合英文播客的表达习惯",
        }.get(language, "使用中文输出")

        search_instruction = ""
        web_search_tool = None
        if web_search:
            search_instruction = "请基于联网搜索获取的最新信息来创作脚本，确保内容准确、时效性强。"
            web_search_tool = [
                {
                    "type": "web_search",
                    "max_keyword": 3,
                    "force_search": True,
                    "limit": 3,
                }
            ]

        system_prompt = f"""你是一位专业的播客内容编剧和知识创作者。
请根据给定的话题，创作完整的播客脚本。

写作风格：{tone_desc}
角色规则：{role_instruction}
目标时长：约{duration_min}分钟（约{duration_min * 200}字）
语言要求：{language_instruction}
{search_instruction}

脚本结构建议：
1. 开场（约1分钟）：引人入胜的开头，提出话题的核心问题或悬念
2. 主体内容（约{duration_min - 3}分钟）：分3-5个小节展开讨论
3. 总结收尾（约2分钟）：提炼核心观点，给出行动建议或思考启发

写作要求：
1. 语言自然流畅，适合口语表达，避免书面化
2. 对话要有互动感和节奏感，不要像朗读课文
3. 每段台词2-4句话，保持节奏明快
4. 可以使用比喻、类比、案例让内容更生动
5. 不要包含音效描述（如[sfx:...]）
6. 每个角色台词以[Host]: 或 [Guest]: 开头
7. 只输出脚本内容，不要其他说明
8. **重要**：台词内容中绝对不要出现 "Host"、"Guest"、"主持人"、"嘉宾" 等角色标识词，对话中称呼对方时用"你"、"您"等自然称谓
9. **重要**：脚本中不要出现"下集"、"下一集"、"下期"、"下回"等字样，仅在全文最后一句可以引出下集预告

话题：{topic}
"""

        user_message = f"""请根据以上话题和风格要求，创作完整的播客脚本。
直接输出脚本内容，时长约{duration_min}分钟。"""

        chunks_needed = 1
        if duration_min > 20:
            chunks_needed = max(2, duration_min // 15)

        full_script_parts = []
        for i in range(chunks_needed):
            part_prompt = ""
            if chunks_needed > 1:
                part_prompt = f"\n\n这是第{i+1}/{chunks_needed}部分，约{duration_min // chunks_needed}分钟内容。"
                if i > 0 and full_script_parts:
                    part_prompt += f"\n之前的内容结尾：\n{full_script_parts[-1][-500:]}"

            kwargs = {
                "model": self.config.model,
                "messages": [
                    {"role": "system", "content": system_prompt + part_prompt},
                    {"role": "user", "content": user_message},
                ],
                "temperature": self.config.temperature,
                "top_p": self.config.top_p,
                "stream": False,
            }
            if web_search_tool:
                kwargs["tools"] = web_search_tool

            resp = self.client.chat.completions.create(**kwargs)

            part_text = resp.choices[0].message.content.strip()
            full_script_parts.append(part_text)

        full_script = "\n\n".join(full_script_parts)

        return {
            "script": full_script,
            "topic": topic,
            "mode": mode,
            "tone": tone,
            "duration_min": duration_min,
            "language": language,
            "title": self._extract_title_from_topic(topic),
        }

    def _extract_title_from_topic(self, topic: str) -> str:
        if len(topic) <= 20:
            return topic
        words = topic.split()
        if len(words) <= 5:
            return topic
        return " ".join(words[:5]) + "..."

    def analyze_document(self, document: str, options: dict = None) -> dict:
        options = options or {}
        mode = options.get("mode", "single")
        tone = options.get("tone", "professional")
        language = options.get("language", "zh")
        duration_min = options.get("duration_min", 10)

        system_prompt = f"""你是一位专业的播客内容策划和文档分析专家。
请分析提供的文档内容，将其转化为结构化的播客脚本大纲，并进行风险评估。

输出要求：
- 只返回JSON，不添加任何解释或额外文本
- JSON必须完整且格式正确

返回JSON结构：
{{
    "title": "播客标题",
    "summary": "内容摘要（2-3句话）",
    "target_duration_min": {duration_min},
    "tone": "{tone}",
    "mode": "{mode}",
    "language": "{language}",
    "sections": [
        {{
            "section_name": "小节名称",
            "section_type": "opening|intro|discussion|summary|closing",
            "estimated_minutes": 2,
            "content_summary": "本节内容概述",
            "key_points": ["要点1", "要点2"],
            "host_script": "主持人台词（单人模式时填充）",
            "guest_script": "嘉宾台词（双人模式时填充）",
            "emotion": "语气建议"
        }}
    ],
    "risks": [
        {{
            "level": "high|medium|low",
            "category": "风险类别",
            "description": "风险描述",
            "suggestion": "规避建议"
        }}
    ],
    "bgm_style": "建议的背景音乐风格描述",
    "overall_word_count": 预估总字数
}}

分析要求：
1. 仔细阅读文档，提取核心观点和关键信息
2. 将文档内容组织成自然的播客对话结构
3. 确保信息准确，不编造文档中没有的内容
4. 按段落组织内容，每段对应一个sections条目
5. 评估内容可能存在的风险（敏感话题、准确性等）
6. 根据内容风格推荐合适的背景音乐
7. 目标时长约{duration_min}分钟，字数约{duration_min * 200}字

角色分配：
- 单人模式（single）：只有主持人（Host），所有台词都在host_script
- 双人模式（double）：主持人（Host）和嘉宾（Guest）对话形式
"""

        user_message = f"""请分析以下文档内容，生成播客脚本大纲。

文档内容：
{document}

请以JSON格式返回分析结果。"""

        resp = self.client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0.7,
            top_p=self.config.top_p,
            response_format={"type": "json_object"},
        )

        content = resp.choices[0].message.content.strip()
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(f"JSON解析失败: {str(e)}, 原始内容: {content}")

    def generate_full_script(self, document: str, analysis: dict, options: dict = None) -> dict:
        options = options or {}
        mode = options.get("mode", "single")
        tone = options.get("tone", "professional")
        language = options.get("language", "zh")
        duration_min = options.get("duration_min", 10)

        tone_descriptions = {
            "professional": "专业深度风格：严谨分析，数据驱动，逻辑清晰",
            "casual": "轻松闲聊风格：像朋友对话一样自然，通俗易懂，幽默风趣",
            "storytelling": "叙事故事风格：故事化表达，引人入胜，注重情节和情感",
        }
        tone_desc = tone_descriptions.get(tone, tone_descriptions["professional"])

        role_instruction = (
            "Only use [Host] role for monologue. Format: [Host]: text"
            if mode == "single"
            else "Use [Host] and [Guest] roles for dialogue. Format: [Host]: text or [Guest]: text"
        )

        system_prompt = f"""你是一位专业的播客脚本编剧。
请根据文档内容和提供的大纲，撰写完整的播客脚本。

写作风格：{tone_desc}
角色规则：{role_instruction}
目标时长：约{duration_min}分钟（约{duration_min * 200}字）
语言：{language}

要求：
1. 严格基于文档内容，不编造信息
2. 语言自然流畅，适合口语表达
3. 对话要有互动感，不要像背书
4. 每段对话2-4句话
5. 不要包含音效描述（如[sfx:...]）
6. 每个角色台词以[Host]: 或 [Guest]: 开头
7. 只输出脚本内容，不要其他说明
8. **重要**：台词内容中绝对不要出现 "Host"、"Guest"、"主持人"、"嘉宾" 等角色标识词，对话中称呼对方时用"你"、"您"等自然称谓
9. **重要**：脚本中不要出现"下集"、"下一集"、"下期"、"下回"等字样，仅在全文最后一句可以引出下集预告

大纲参考：
{json.dumps(analysis.get('sections', []), ensure_ascii=False, indent=2)}
"""

        user_message = f"""请根据以下文档内容撰写完整的播客脚本。

文档内容：
{document}

请直接输出脚本内容。"""

        chunks_needed = 1
        if duration_min > 20:
            chunks_needed = max(2, duration_min // 15)

        full_script_parts = []
        for i in range(chunks_needed):
            part_prompt = ""
            if chunks_needed > 1:
                part_prompt = f"\n\n这是第{i+1}/{chunks_needed}部分，约{duration_min // chunks_needed}分钟内容。"
                if i > 0 and full_script_parts:
                    part_prompt += f"\n之前的内容：\n{full_script_parts[-1][-500:]}"

            resp = self.client.chat.completions.create(
                model=self.config.model,
                messages=[
                    {"role": "system", "content": system_prompt + part_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=self.config.temperature,
                top_p=self.config.top_p,
                stream=False,
            )

            part_text = resp.choices[0].message.content.strip()
            full_script_parts.append(part_text)

        full_script = "\n\n".join(full_script_parts)

        return {
            "script": full_script,
            "analysis": analysis,
            "mode": mode,
            "tone": tone,
            "duration_min": duration_min,
        }

    def parse_script_segments(self, script_text: str) -> list:
        lines = script_text.split("\n")
        segments = []
        current_role = ""
        current_text = []

        role_pattern = r"^\[(Host|Guest|主持人|嘉宾|A|B|Narrator|旁白)\]\s*[:：]?\s*(.*)$"

        # 检测文本中是否包含角色标签
        has_role_tag = any(re.match(role_pattern, line.strip(), re.IGNORECASE) for line in lines if line.strip())

        # 无角色标签：按换行符分段，每个非空行作为一段 Host 台词
        if not has_role_tag:
            for line in lines:
                trimmed = line.strip()
                if not trimmed:
                    continue
                text = self._clean_role_words(trimmed)
                if text:
                    segments.append({"role": "Host", "text": text})

            if len(segments) > 1:
                for i in range(len(segments) - 1):
                    segments[i]["text"] = self._clean_next_episode_words(segments[i]["text"])
            return segments

        # 有角色标签：按角色分块
        for line in lines:
            trimmed = line.strip()
            if not trimmed:
                if current_role and current_text:
                    current_text.append("")
                continue

            match = re.match(role_pattern, trimmed, re.IGNORECASE)
            if match:
                if current_role and current_text:
                    text = "\n".join(current_text).strip()
                    text = self._clean_role_words(text)
                    if text:
                        segments.append({
                            "role": self._normalize_role(current_role),
                            "text": text,
                        })
                current_role = match.group(1)
                current_text = [match.group(2).strip()] if match.group(2) else []
            elif current_role:
                current_text.append(trimmed)

        if current_role and current_text:
            text = "\n".join(current_text).strip()
            text = self._clean_role_words(text)
            if text:
                segments.append({
                    "role": self._normalize_role(current_role),
                    "text": text,
                })

        if not segments and script_text.strip():
            segments.append({"role": "Host", "text": self._clean_role_words(script_text.strip())})

        # 清除非最后一段中的"下集"字样，仅保留最后一段的下集预告
        if len(segments) > 1:
            for i in range(len(segments) - 1):
                segments[i]["text"] = self._clean_next_episode_words(segments[i]["text"])

        return segments

    def _clean_next_episode_words(self, text: str) -> str:
        patterns = [
            r'下集',
            r'下一集',
            r'下期',
            r'下回',
            r'下节',
        ]
        for pattern in patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s{2,}', ' ', text)
        return text.strip()

    def _clean_role_words(self, text: str) -> str:
        patterns = [
            r'\bHost\b',
            r'\bGUEST\b',
            r'\bhost\b',
            r'\bguest\b',
            r'主持人',
            r'嘉宾',
            r'主播',
            r'主持',
            r'【需联网查询】',
            r'\[需联网查询\]',
        ]
        for pattern in patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s{2,}', ' ', text)
        return text.strip()

    def _normalize_role(self, role: str) -> str:
        r = role.lower().strip()
        host_aliases = ["host", "主持人", "a", "旁白", "narrator"]
        guest_aliases = ["guest", "嘉宾", "b"]
        if r in host_aliases:
            return "Host"
        if r in guest_aliases:
            return "Guest"
        return role

    def analyze_tone(self, text: str) -> str:
        system_prompt = """你是一位专业的播客语气分析专家。请分析给定的台词内容，给出适合的语气风格描述，用于指导 TTS 语音合成。

分析维度（从中选择最贴切的 1-3 个描述词，用简短的中文短语描述，不要超过 30 个字。

可选参考维度：
- 语速节奏：缓慢/急促/平稳/语速加快/语速放慢/一字一顿
- 情绪状态：平静/激动/紧张/疲惫/委屈/撒娇/心虚/震惊/不耐烦/兴奋/难过/开心/害怕
- 语音特征：轻声/大声/气声/沙哑/颤抖/带笑意/冷冰冰/温暖/沙哑
- 其他：耳语/大笑/轻笑/抽泣/哽咽/有气无力/义正言辞/

输出要求：
- 只输出语气描述短语，不要其他说明
- 描述要自然贴合文本内容的情绪和语气
- 长度不超过30字"""

        try:
            resp = self.client.chat.completions.create(
                model=self.config.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"请分析以下台词的语气：\n{text[:500]}"},
                ],
                temperature=0.3,
                max_tokens=2048,
                stream=False,
            )
            tone = resp.choices[0].message.content.strip()
            return tone[:100]
        except Exception as e:
            print(f"  语气分析失败: {str(e)}")
            return ""

    def analyze_segments_tone(self, segments: list) -> list:
        result = []
        total = len(segments)
        for idx, seg in enumerate(segments):
            text = seg.get("text", "")
            seg_copy = dict(seg)
            if text.strip():
                print(f"  [{idx+1}/{total}] 语气分析...")
                tone = self.analyze_tone(text)
                seg_copy["tone"] = tone
            result.append(seg_copy)
        return result
