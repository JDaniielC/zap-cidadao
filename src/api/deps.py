"""Shared dependencies for API routes."""

from fastapi import Query


def pagination_params(
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(20, ge=1, le=100, description="Items per page"),
) -> dict:
    return {"page": page, "per_page": per_page, "offset": (page - 1) * per_page}
