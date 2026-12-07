import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from freelm import FreeLLM

API_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(API_ROOT / ".env")

if not any(
    os.getenv(name)
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")
):
    print("No provider key is configured in apps/api/.env.", file=sys.stderr)
    raise SystemExit(1)

try:
    response = FreeLLM.from_env(strategy="priority").chat(
        [{"role": "user", "content": "Say hi in 3 words"}],
        model="chat:fast",
    )
except Exception:
    print("The AI check failed. Verify provider configuration and try again.", file=sys.stderr)
    raise SystemExit(1) from None

print(response.text)
print(getattr(response, "provider", "unknown provider"))