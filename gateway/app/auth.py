from __future__ import annotations

from fastapi import Header, HTTPException, status

from app.config import get_settings


class APIKeyAuth:
    async def __call__(
        self,
        x_api_key: str | None = Header(default=None),
    ) -> None:
        expected_api_key = get_settings().api_key
        if not x_api_key or x_api_key != expected_api_key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API key.",
            )
