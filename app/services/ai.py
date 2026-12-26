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
from app.services.veo_delivery import resolve_veo_delivery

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


def _quality_issues(text: str, preferred_name: str, is_preview: bool = False) -> list[str]:
    issues: list[str] = []
    if not text.strip():
        return ["пустой текст"]
    if _looks_like_marketing(text):
        issues.append("убери сервисные/продающие фразы (например, «если хотите…»)")
    wc = _word_count(text)
    if is_preview:
        if wc < 6:
            issues.append(f"превью слишком короткое ({wc} слов) — нужно 6–10 слов, один хук")
        if wc > 12:
            issues.append(f"превью слишком длинное ({wc} слов) — сократи до 6–10 слов")
    else:
        if wc < 25:
            issues.append(f"текст слишком короткий ({wc} слов) — нужно 25–38 слов, 2–3 ясных предложения")
        if wc > 38:
            issues.append(f"текст слишком длинный ({wc} слов) — сократи до 25–38 слов (~16 секунд речи)")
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


def _detect_style(style: str, voice: str = "") -> str:
    delivery = resolve_veo_delivery(voice)
    if delivery:
        return delivery.llm_style
    s = (style or "").lower()
    if any(k in s for k in ["юмор", "fun", "смеш", "весёл", "энергич", "playful"]):
        return "fun"
    if any(k in s for k in ["официал", "делов", "formal", "торжествен", "ceremonial"]):
        return "formal"
    return "warm"


def script_context_for_order(order: VideoOrder) -> dict[str, str]:
    """Resolved style / gender / delivery used by gpt-4o and the fallback writer."""
    delivery = resolve_veo_delivery(order.voice or "")
    return {
        "style": _detect_style(order.style or "", order.voice or ""),
        "narrator_gender": _resolve_narrator_gender(order.voice or "", order.avatar or ""),
        "delivery_mood": delivery.mood if delivery else "inherit",
        "delivery_voice": (delivery.voice_label_en or delivery.label) if delivery else "",
    }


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

    delivery = resolve_veo_delivery(voice_id)
    if delivery and delivery.gender in {"male", "female"}:
        return delivery.gender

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
    def generate_script(
        self,
        order: VideoOrder,
        is_preview: bool,
        extra_user_instruction: str = "",
    ) -> str:
        preferred_name = _extract_preferred_name(order.description_raw or "")
        narrator_gender = script_context_for_order(order)["narrator_gender"]
        if settings.ai_provider == "openai" and settings.ai_api_key:
            try:
                text = self._generate_openai(
                    order, is_preview,
                    preferred_name=preferred_name,
                    narrator_gender=narrator_gender,
                    extra_user_instruction=extra_user_instruction,
                )
                text = _apply_quality_fixes(text)
                if has_forbidden_content(text):
                    text = apply_safe_constraints(text)
                issues = _quality_issues(text, preferred_name, is_preview=is_preview)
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
        style = _detect_style(order.style or "теплый", order.voice or "")
        recipient_type = _detect_recipient_type(order.recipient or "", order.description_raw or "")

        # Gender-aware short adjectives
        def g(male: str, female: str, neutral: str = "") -> str:
            if narrator_gender == "female":
                return female
            if narrator_gender == "male":
                return male
            return neutral or male

        is_formal = style == "formal" or any(k in style for k in ["официал", "делов", "formal", "торжествен"])
        is_fun = style == "fun" or any(k in style for k in ["юмор", "fun", "смеш", "дерзк", "прикол", "весёл", "энергич"])

        if is_preview:
            if is_formal and has_name:
                return f"{person}, поздравляем вас с {occasion}!"
            if is_formal:
                return f"Поздравляем вас с {occasion} от всей души!"
            if has_name:
                return f"Привет, {person}! Поздравляю тебя с {occasion}!"
            return f"Привет! Поздравляю тебя с {occasion}!"

        if is_formal:
            address = person if has_name else "Уважаемый коллега"
            if recipient_type == "coworker":
                return (
                    f"{address}, примите искренние поздравления по случаю {occasion}. "
                    f"{g('Уверен', 'Уверена', 'Мы уверены')}, ваш вклад в общее дело трудно переоценить. "
                    "Пусть впереди будут новые задачи, спокойная уверенность и заслуженные успехи."
                )
            return (
                f"{address}, от всей души поздравляем вас с {occasion}. "
                "Пусть этот день принесёт радость, тепло и спокойную уверенность. "
                "Благополучия, светлых планов и новых добрых встреч вам."
            )
        if is_fun:
            hello = f"Привет, {person}!" if has_name else "Привет!"
            return (
                f"{hello} Ты из тех людей, кто делает любой день намного лучше просто своим появлением. "
                f"С {occasion} — радости, энергии и побольше поводов искренне смеяться!"
            )
        hello = f"Привет, {person}!" if has_name else "Привет!"
        if recipient_type == "coworker":
            return (
                f"{hello} Поздравляю с {occasion} — так {g('рад', 'рада')} за тебя и за твой честный труд. "
                "Пусть задуманное обязательно сбывается, а каждый день приносит только хорошее."
            )
        return (
            f"{hello} От души поздравляю тебя с {occasion} — пусть рядом будут люди, которых ты любишь. "
            "Пусть этот день останется тёплым, светлым и по-настоящему твоим."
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
        ctx = script_context_for_order(order)
        style = ctx["style"]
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
            narrator_gender=ctx["narrator_gender"] or narrator_gender,
            delivery_mood=ctx["delivery_mood"],
            delivery_voice=ctx["delivery_voice"],
        )
        user_prompt = (
            PREVIEW_PROMPT_TEMPLATE
            if is_preview
            else (
                "Сделай полную версию поздравления: 25–38 слов, 2–3 ясных предложения, "
                "около 16 секунд устной русской речи. Первая фраза — короткий хук на 6–10 слов "
                "(~4 секунды), который можно показать отдельно как видеопревью."
            )
        )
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
