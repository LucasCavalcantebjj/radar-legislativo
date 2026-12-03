import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
CAMARA_BASE_URL = os.getenv("CAMARA_BASE_URL", "https://dadosabertos.camara.leg.br/api/v2")
IA_MAX_PROPOSICOES = int(os.getenv("IA_MAX_PROPOSICOES", "10"))
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
RUNNER_SECRET = os.getenv("RUNNER_SECRET", "")
