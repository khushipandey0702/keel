import sys
from pathlib import Path

from dotenv import load_dotenv

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.agent import build_freelm_client
from app.errors import AppError


def main() -> int:
    load_dotenv(API_ROOT / ".env")
    try:
        client = build_freelm_client()
    except AppError as exc:
        if exc.code == "AI_NOT_CONFIGURED":
            print("No provider key is configured in apps/api/.env.", file=sys.stderr)
        else:
            print(
                "The AI check failed. Verify provider configuration and try again.",
                file=sys.stderr,
            )
        return 1
    except Exception:
        print(
            "The AI check failed. Verify provider configuration and try again.",
            file=sys.stderr,
        )
        return 1

    try:
        response = client.chat(
            [{"role": "user", "content": "Say hi in 3 words"}],
            model="chat:fast",
        )
    except Exception:
        print(
            "The AI check failed. Verify provider configuration and try again.",
            file=sys.stderr,
        )
        return 1
    finally:
        client.close()

    print(response.text)
    print(getattr(response, "provider", "unknown provider"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
