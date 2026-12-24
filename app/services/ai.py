import logging
import re

import httpx

from app.config import settings
from app.models import VideoOrder
from app.services.moderation import (
    PREVIEW_PROMPT_TEMPLATE,
    SYSTEM_PROMPT_TEMPLATE,
    apply_safe_constraints,
    extract_name_from_description,
    has_forbidden_content,
    sanitize_tts_text,
)

logger = logging.getLogger(__name__)

def _extract_preferred_name(description: str) -> str:
    text = description or ""
    match = re.search(r"(?:все\s+зовут|для\s+всех\s+он|для\s+всех\s+она)\s+([А-ЯЁ][а-яё]{1,})", text, re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.search(r"\bзовут\s+([А-ЯЁ][а-яё]{1,})\b", text)
    if match:
        return match.group(1)
    return ""


def _first_sentence(text: str) -> str:
    normalized = (text or "").strip()
    for sep in [".", "!", "?"]:
        idx = normalized.find(sep)
        if idx != -1:
            return normalized[: idx + 1]
    return normalized


def _drop_meta_prefix(text: str) -> str:
    t = (text or "").strip()
    if t.lower().startswith("превью"):
        first = _first_sentence(t)
        rest = t[len(first) :].strip()
        return rest or t
    return t


def _looks_like_marketing(text: str) -> bool:
    lower = (text or "").lower()
    return any(phrase in lower for phrase in ["если хотите", "мы можем", "сделаем финальную", "усилим персональные"])


def _word_count(text: str) -> int:
    return len((text or "").split())


def _quality_issues(text: str, preferred_name: str) -> list[str]:
    issues: list[str] = []
    if not text.strip():
        return ["пустой текст"]
    if _looks_like_marketing(text):
        issues.append("убери сервисные/продающие фразы (например, «если хотите…»)")
    wc = _word_count(text)
    if wc < 40:
        issues.append(f"текст слишком короткий ({wc} слов) — нужно минимум 50 слов, четыре блока")
    if wc > 130:
        issues.append(f"текст слишком длинный ({wc} слов) — сократи до 70–120 слов")
    if preferred_name:
        first = _first_sentence(text).lower()
        if preferred_name.lower() not in first:
            issues.append(f"начни с обращения по имени «{preferred_name}» в первой фразе")
    if any(ch in text for ch in ["*", "#", "@", "`"]):
        issues.append("убери спецсимволы/разметку")
    # Check for generic filler phrases
    lower = text.lower()
    fillers = ["здоровья и счастья", "всего самого", "успехов во всём", "долгих лет"]
    found = [f for f in fillers if f in lower]
    if found:
        issues.append(f"замени шаблонные пожелания на конкретные и образные (убери: {', '.join(found)})")
    return issues


def _apply_quality_fixes(text: str) -> str:
    t = sanitize_tts_text(text)
    t = _drop_meta_prefix(t)
    return t

def _detect_recipient_type(recipient: str, description: str) -> str:
    text = f"{recipient} {description}".lower()
    if any(k in text for k in ["коллег", "сотруд", "началь", "руковод", "отдел", "команд"]):
        return "coworker"
    if any(k in text for k in ["мама", "пап", "брат", "сестр", "сын", "дочь", "муж", "жена", "сем"]):
        return "family"
    if any(k in text for k in ["друг", "подруг", "друж"]):
        return "friend"
    return "other"


def _detect_occasion_type(occasion: str, description: str) -> str:
    text = f"{occasion} {description}".lower()
    if any(k in text for k in ["день рожд", "др", "юбиле"]):
        return "birthday"
    if any(k in text for k in ["годовщ", "свадьб", "отношен"]):
        return "anniversary"
    if any(k in text for k in ["проект", "работ", "ребрендинг", "повышен", "запуск"]):
        return "work"
    return "other"


def _detect_style(style: str) -> str:
    s = (style or "").lower()
    if any(k in s for k in ["юмор", "fun", "смеш"]):
        return "fun"
    if any(k in s for k in ["официал", "делов", "formal"]):
        return "formal"
    return "warm"


def _detect_avatar_type(avatar: str) -> str:
    a = (avatar or "").lower()
    if any(k in a for k in ["cartoon", "мульт", "fun"]):
        return "cartoon"
    if any(k in a for k in ["host", "ведущ", "speaker", "business"]):
        return "host"
    return "auto"


def _resolve_narrator_gender(voice_id: str, avatar_id: str) -> str:
    """Return 'male', 'female', or 'unknown' based on the selected voice/avatar."""
    from app.services.demo_catalog import DEMO_VOICES, DEMO_AVATARS  # noqa: PLC0415

    # 1. Try voice_id lookup in demo catalog
    for v in DEMO_VOICES:
        if v.id == voice_id:
            return v.gender

    # 2. Fall back to the default voice of the selected avatar
    for a in DEMO_AVATARS:
        if a.id == avatar_id:
            for v in DEMO_VOICES:
                if v.id == a.default_voice_id:
                    return v.gender

    # 3. Heuristics on voice_id string
    vid = (voice_id or "").lower()
    if any(k in vid for k in ["female", "f_", "_f", "женск", "надя", "дарья", "лариса", "аня", "анна"]):
        return "female"
    if any(k in vid for k in ["male", "m_", "_m", "мужск", "андрей", "дмитрий", "олег", "илья"]):
        return "male"

    return "unknown"


class AiService:
    def generate_script(self, order: VideoOrder, is_preview: bool) -> str:
        preferred_name = _extract_preferred_name(order.description_raw or "")
        narrator_gender = _resolve_narrator_gender(order.voice or "", order.avatar or "")
        if settings.ai_provider == "openai" and settings.ai_api_key:
            try:
                text = self._generate_openai(
                    order, is_preview,
                    preferred_name=preferred_name,
                    narrator_gender=narrator_gender,
                )
                text = _apply_quality_fixes(text)
                if has_forbidden_content(text):
                    text = apply_safe_constraints(text)
                issues = _quality_issues(text, preferred_name)
                if issues:
                    correction = "Исправь текст строго по правилам. " + " ".join(issues) + "."
                    text2 = self._generate_openai(
                        order,
                        is_preview,
                        preferred_name=preferred_name,
                        narrator_gender=narrator_gender,
                        extra_user_instruction=correction,
                    )
                    text2 = _apply_quality_fixes(text2)
                    if text2 and not has_forbidden_content(text2):
                        text = text2
                return text
            except Exception as exc:
                exc_str = str(exc)
                if "403" in exc_str:
                    logger.error(
                        "openai_key_forbidden: AI_API_KEY is invalid or account has no credits. "
                        "Using fallback template. Check your OpenAI key at platform.openai.com",
                        extra={"order_id": order.id},
                    )
                else:
                    logger.exception("ai_generation_failed", extra={"order_id": order.id, "is_preview": is_preview})

        text = self._generate_fallback(order, is_preview, narrator_gender=narrator_gender)
        return _apply_quality_fixes(text)

    def _generate_fallback(self, order: VideoOrder, is_preview: bool, narrator_gender: str = "unknown") -> str:
        name = extract_name_from_description(order.description_raw or "")
        has_name = name and name != "друг"
        person = name if has_name else "дорогой друг"
        occasion = (order.occasion or "этот особый день").strip()
        style = (order.style or "теплый").lower().strip()
        recipient_type = _detect_recipient_type(order.recipient or "", order.description_raw or "")

        # Gender-aware short adjectives
        def g(male: str, female: str, neutral: str = "") -> str:
            if narrator_gender == "female":
                return female
            if narrator_gender == "male":
                return male
            return neutral or male

        # Build a greeting opener
        # For fun/warm: open with name, then don't repeat in core body
        # For formal: skip casual opener, use address in core
        is_formal = any(k in style for k in ["официал", "делов", "formal"])
        if is_formal:
            opener = ""
            address = f"{person}," if has_name else "Уважаемый коллега,"
        elif has_name:
            opener = f"Привет, {person}!"
            address = ""   # name already used in opener
        else:
            opener = "Привет!"
            address = "Дорогой друг,"

        # addr_prefix: used at start of a sentence when opener didn't already say the name
        addr_prefix = f"{address} " if address else ""

        # Style-aware core lines
        if any(k in style for k in ["юмор", "fun", "смеш", "дерзк", "прикол"]):
            core = (
                f"{addr_prefix}Знаешь, ты из тех людей, "
                "которые делают любой день лучше просто своим появлением. "
                f"Так что с {occasion} — и пусть всё складывается только в твою пользу!"
            )
            closing = f"Так {g('рад', 'рада')} поздравить тебя! Радости, энергии и побольше поводов смеяться!"
        elif any(k in style for k in ["официал", "делов", "formal"]):
            if recipient_type == "coworker":
                core = (
                    f"{addr_prefix}примите искренние поздравления по случаю {occasion}. "
                    "Ваш профессионализм и вклад в общее дело трудно переоценить. "
                    f"{g('Уверен', 'Уверена')}, что впереди вас ждут новые интересные задачи и заслуженные успехи."
                )
                closing = "Желаем крепкого здоровья, уверенности и новых профессиональных вершин."
            else:
                core = (
                    f"{addr_prefix}от всей души поздравляем с {occasion}. "
                    "Пусть этот день принесёт вам радость, тепло и хорошее настроение."
                )
                closing = "Здоровья, благополучия и успехов во всём!"
        else:
            # warm — default
            if recipient_type == "coworker":
                core = (
                    f"{addr_prefix}поздравляю с {occasion}! "
                    f"Так {g('рад', 'рада')} за тебя — это заслуженное признание твоего труда. "
                    "Ты классный человек и отличный специалист."
                )
                closing = "Пусть всё задуманное обязательно сбудется, а каждый день приносит только хорошее!"
            else:
                core = (
                    f"{addr_prefix}поздравляю с {occasion}! "
                    "Пусть рядом будут люди, которых любишь, "
                    "а этот день останется в памяти как один из самых тёплых."
                )
                closing = "Здоровья, радости и всего самого лучшего тебе!"

        # Capitalise first letter of each sentence fragment so joins look clean.
        if core:
            core = core[0].upper() + core[1:]

        def _join(*parts: str) -> str:
            return " ".join(p.strip() for p in parts if p.strip())

        if is_preview:
            return _join(opener, core, closing)
        return _join(
            opener, core,
            "Это поздравление — специально для тебя, с личными акцентами и нужным настроением.",
            closing,
        )

    def _generate_openai(
        self,
        order: VideoOrder,
        is_preview: bool,
        preferred_name: str = "",
        narrator_gender: str = "unknown",
        extra_user_instruction: str = "",
    ) -> str:
        description = order.description_raw or ""
        recipient_type = _detect_recipient_type(order.recipient or "", description)
        occasion_type = _detect_occasion_type(order.occasion or "", description)
        style = _detect_style(order.style or "")
        avatar_type = _detect_avatar_type(order.avatar or "")
        occasion_text = order.occasion or ""

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            recipient_type=recipient_type,
            description_raw=description,
            preferred_name=preferred_name,
            occasion_type=occasion_type,
            occasion_text=occasion_text,
            style=style,
            avatar_type=avatar_type,
            narrator_gender=narrator_gender,
        )
        user_prompt = PREVIEW_PROMPT_TEMPLATE if is_preview else "Сделай полную версию поздравления по тем же правилам."
        if extra_user_instruction:
            user_prompt = f"{user_prompt}\n\n{extra_user_instruction}"
        # Do NOT repeat description/recipient/occasion here — they are already in the system prompt.
        # Repeating them causes the model to awkwardly echo fragments in the output.
        user_input = user_prompt
        payload = {
            "model": settings.ai_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_input},
            ],
            "temperature": 0.85,
        }
        headers = {"Authorization": f"Bearer {settings.ai_api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(f"{settings.ai_api_base}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return (data["choices"][0]["message"]["content"] or "").strip()


ai_service = AiService()
