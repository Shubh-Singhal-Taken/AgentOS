"""Entry point: `python -m agentos` (development) or the packaged `agentos-backend.exe`."""
import uvicorn

from agentos.app import Settings, create_app


def main() -> None:
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
