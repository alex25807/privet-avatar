"""Split Russian greeting text into balanced spoken segments for multi-clip Veo renders."""

from __future__ import annotations

import re

_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")
_CLAUSE_RE = re.compile(r"(?<=[,;:—–-])\s+|\s+(?=а\s|но\s|и\s|чтобы\s|потому\s)", re.IGNORECASE)


def _word_count(text: str) -> int:
    return len((text or "").split())


def _split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_RE.split((text or "").strip()) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _split_clauses(text: str) -> list[str]:
    parts = [p.strip() for p in _CLAUSE_RE.split(text) if p and p.strip()]
    return parts if len(parts) > 1 else [text.strip()]


def _split_by_words(text: str, count: int) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""] * count
    if count <= 1:
        return [" ".join(words)]
    n = len(words)
    base, extra = divmod(n, count)
    segments: list[str] = []
    idx = 0
    for i in range(count):
        take = base + (1 if i < extra else 0)
        take = max(take, 1 if idx < n else 0)
        chunk = words[idx : idx + take]
        idx += take
        segments.append(" ".join(chunk).strip())
    if idx < n:
        segments[-1] = (segments[-1] + " " + " ".join(words[idx:])).strip()
    return [s for s in segments if s] or [text]


def _units_for_count(text: str, count: int) -> list[str]:
    expanded: list[str] = []
    for sentence in _split_sentences(text):
        expanded.extend(_split_clauses(sentence))
    if len(expanded) >= count:
        return expanded
    if expanded:
        longest = max(range(len(expanded)), key=lambda i: _word_count(expanded[i]))
        needed = count - (len(expanded) - 1)
        if needed > 1 and _word_count(expanded[longest]) >= needed:
            pieces = _split_by_words(expanded[longest], needed)
            return expanded[:longest] + pieces + expanded[longest + 1 :]
    return expanded or [text.strip()]


def _balance_groups(units: list[str], count: int) -> list[str]:
    if count <= 1:
        return [" ".join(units).strip()]
    n = len(units)
    if n == 0:
        return [""]
    if n < count:
        padded = list(units)
        while len(padded) < count:
            longest = max(range(len(padded)), key=lambda i: _word_count(padded[i]))
            words = padded[longest].split()
            if len(words) < 2:
                break
            mid = max(len(words) // 2, 1)
            padded[longest : longest + 1] = [" ".join(words[:mid]), " ".join(words[mid:])]
        return [p.strip() for p in padded[:count] if p.strip()] or [" ".join(units)]

    weights = [_word_count(u) or 1 for u in units]
    prefix = [0]
    for weight in weights:
        prefix.append(prefix[-1] + weight)
    total = prefix[-1]
    target = total / count
    inf = 10**9
    cost = [[inf] * (n + 1) for _ in range(count + 1)]
    prev = [[-1] * (n + 1) for _ in range(count + 1)]
    cost[0][0] = 0.0
    for groups in range(1, count + 1):
        for end in range(groups, n + 1):
            for start in range(groups - 1, end):
                group_weight = prefix[end] - prefix[start]
                candidate = cost[groups - 1][start] + abs(group_weight - target)
                if candidate < cost[groups][end]:
                    cost[groups][end] = candidate
                    prev[groups][end] = start
    cuts: list[tuple[int, int]] = []
    end = n
    for groups in range(count, 0, -1):
        start = prev[groups][end]
        if start < 0:
            return [" ".join(units).strip()]
        cuts.append((start, end))
        end = start
    cuts.reverse()
    return [" ".join(units[start:stop]).strip() for start, stop in cuts]


def split_hook_and_continuation(text: str, max_hook_words: int = 10) -> tuple[str, str]:
    """Split a 16s greeting into a ~4s opening hook and the paid continuation."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "", ""
    sentences = _split_sentences(cleaned)
    hook = sentences[0] if sentences else cleaned
    if _word_count(hook) > max_hook_words:
        clauses = _split_clauses(hook)
        hook = clauses[0]
    if _word_count(hook) > max_hook_words:
        words = hook.split()[:max_hook_words]
        hook = " ".join(words).rstrip(".,;:—–-")
    hook = hook.strip()
    if cleaned.startswith(hook):
        rest = cleaned[len(hook) :].lstrip(" \t.,;:—–-").strip()
        return hook, rest
    remaining = " ".join(sentences[1:]).strip() if len(sentences) > 1 else ""
    if remaining:
        return hook, remaining
    all_words = cleaned.split()
    return hook, " ".join(all_words[len(hook.split()) :]).strip()


def split_spoken_segments(text: str, count: int) -> list[str]:
    """Split greeting text into `count` spoken segments at sentence/clause boundaries."""
    cleaned = (text or "").strip()
    if count <= 1:
        return [cleaned] if cleaned else [""]
    if not cleaned:
        raise ValueError("cannot split empty greeting text")
    units = _units_for_count(cleaned, count)
    segments = _balance_groups(units, count)
    segments = [s.strip() for s in segments if s.strip()]
    if len(segments) < count:
        segments = _split_by_words(cleaned, count)
    if len(segments) != count:
        raise ValueError(f"failed to split greeting into {count} spoken segments")
    if any(not s for s in segments):
        raise ValueError("spoken segments must be non-empty")
    return segments
