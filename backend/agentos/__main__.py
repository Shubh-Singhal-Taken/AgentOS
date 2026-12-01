"""Entry point: `python -m agentos` (development) or the packaged `agentos-backend.exe`.
`--self-check` verifies a packaged build instead of starting the server."""
import sys

import uvicorn

from agentos.app import Settings, create_app


def main() -> None:
    if "--self-check" in sys.argv:
        from agentos.selfcheck import run

        sys.exit(run())
    if "--llm-check" in sys.argv:
        from agentos.llmcheck import run as check_llm

        sys.exit(check_llm())
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
