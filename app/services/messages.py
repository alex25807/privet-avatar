"""User-facing copy for generation failures.

Technical errors stay in logs and job.error; clients should show these strings.
"""

PREVIEW_FAILED_USER_MESSAGE = (
    "Не удалось сгенерировать превью. Пожалуйста, попробуйте позже."
)

FULL_FAILED_USER_MESSAGE = (
    "Не удалось сгенерировать финальное видео. Оплата сохранена — "
    "пожалуйста, попробуйте позже."
)

GENERATION_FAILED_USER_MESSAGE = (
    "Не удалось сгенерировать видео. Пожалуйста, попробуйте позже."
)
