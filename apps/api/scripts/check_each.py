import os, re
from dotenv import load_dotenv
load_dotenv()
from freelm import FreeLLM, GoogleAIStudio, Groq, OpenRouter

def clean(text):
    return re.sub(r"AIza[0-9A-Za-z_-]+|gsk_\w+|sk-or-[\w-]+", "[redacted]", str(text))[:150]

tests = [
    ("gemini", "GEMINI_API_KEY", GoogleAIStudio),
    ("groq", "GROQ_API_KEY", Groq),
    ("openrouter", "OPENROUTER_API_KEY", OpenRouter),
]
for name, var, cls in tests:
    key = os.getenv(var, "")
    if not key:
        print(name, "-> variable missing or empty")
        continue
    try:
        llm = FreeLLM([cls(key)])
        r = llm.chat([{"role": "user", "content": "Say hi in 3 words"}], model="chat:fast")
        print(name, "-> OK:", r.text.strip()[:40])
    except Exception as e:
        print(name, "-> FAILED:", type(e).__name__, clean(e))