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
