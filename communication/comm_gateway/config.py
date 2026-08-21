import os


COMM_ENV = os.getenv("COMM_ENV", "development")

HERMES_BASE_URL = os.getenv(
    "HERMES_BASE_URL",
    "https://hermes.jobfynder.com",
).rstrip("/")

HERMES_COMM_SHARED_SECRET = os.getenv(
    "HERMES_COMM_SHARED_SECRET",
    "",
)

TELEGRAM_BOT_TOKEN = os.getenv(
    "TELEGRAM_BOT_TOKEN",
    "",
)

TELEGRAM_WEBHOOK_SECRET = os.getenv(
    "TELEGRAM_WEBHOOK_SECRET",
    "",
)

# Queueing/retry/idempotency, added 2026-08-21. RabbitMQ and Redis were
# already running alongside this service, unused, since it was first
# deployed -- this wires them in rather than standing up anything new.
RABBITMQ_URL = os.getenv(
    "RABBITMQ_URL",
    "amqp://rabbitmq:5672/",
)

REDIS_URL = os.getenv(
    "REDIS_URL",
    "redis://redis:6379/0",
)

# Exchange/queue topology (declared idempotently by both the API process
# and the worker on startup -- safe to redeclare, RabbitMQ no-ops if the
# arguments match what's already there).
INTAKE_EXCHANGE = "comm.intake"
INTAKE_QUEUE = "comm.intake.telegram"
INTAKE_ROUTING_KEY = "telegram"

RETRY_EXCHANGE = "comm.intake.retry"
RETRY_QUEUE = "comm.intake.telegram.retry"
RETRY_ROUTING_KEY = "telegram.retry"

DEAD_LETTER_EXCHANGE = "comm.intake.dead"
DEAD_LETTER_QUEUE = "comm.intake.telegram.dead"
DEAD_LETTER_ROUTING_KEY = "telegram.dead"

# Exponential backoff schedule in milliseconds, indexed by retry attempt
# (0-based). After exhausting this list, a message goes to the dead-letter
# queue instead of retrying again.
RETRY_BACKOFF_MS = [5_000, 15_000, 60_000, 300_000, 900_000]
COMM_MAX_RETRIES = int(os.getenv("COMM_MAX_RETRIES", str(len(RETRY_BACKOFF_MS))))

# How long an inbound message's dedup key lives in Redis. Telegram retries
# a webhook delivery on timeout; this window needs to comfortably outlast
# any realistic retry window on Telegram's side.
DEDUP_TTL_SECONDS = int(os.getenv("COMM_DEDUP_TTL_SECONDS", str(24 * 60 * 60)))
