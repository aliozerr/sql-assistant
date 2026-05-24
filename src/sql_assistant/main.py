from __future__ import annotations

import uvicorn

from sql_assistant.core.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "sql_assistant.api.app:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.reload,
    )


if __name__ == "__main__":
    main()
