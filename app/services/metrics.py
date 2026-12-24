from prometheus_client import Counter, Histogram, generate_latest

step_entries = Counter("bot_step_entries_total", "Entries into bot steps", ["step"])
step_drops = Counter("bot_step_drops_total", "Drop offs on bot steps", ["step"])
payment_conversion = Counter("bot_payment_conversion_total", "Conversions to payment")
preview_duration = Histogram("preview_generation_seconds", "Preview generation time")
full_duration = Histogram("full_generation_seconds", "Full generation time")


def render_metrics() -> bytes:
    return generate_latest()
