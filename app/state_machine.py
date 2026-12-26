from enum import Enum


class UserState(str, Enum):
    START = "start"
    RECIPIENT = "recipient"
    OCCASION = "occasion"
    STYLE = "style"
    AVATAR = "avatar"
    PHOTO_WAIT = "photo_wait"
    VOICE = "voice"
    DESCRIPTION = "description"
    SCRIPT_REVIEW = "script_review"
    PREVIEW_REQUESTED = "preview_requested"
    PREVIEW_WAIT = "preview_wait"
    PREVIEW_SHOW = "preview_show"
    ADJUST_TEXT = "adjust_text"
    PAYMENT_CHOICE = "payment_choice"
    PAYMENT_WAIT = "payment_wait"
    FULL_REQUESTED = "full_requested"
    FULL_WAIT = "full_wait"
    DONE = "done"
    END = "end"
    ERROR = "error"


class OrderStatus(str, Enum):
    DRAFT = "draft"
    PREVIEW_QUEUED = "preview_queued"
    PREVIEW_PROCESSING = "preview_processing"
    PREVIEW_DONE = "preview_done"
    PREVIEW_FAILED = "preview_failed"
    PAYMENT_WAIT = "payment_wait"
    PAID = "paid"
    FULL_QUEUED = "full_queued"
    FULL_PROCESSING = "full_processing"
    FULL_DONE = "full_done"
    FULL_FAILED = "full_failed"
    CANCELLED = "cancelled"


ALLOWED_STATUSES = {"queued", "processing", "done", "failed"}
