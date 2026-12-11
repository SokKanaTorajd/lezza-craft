"""Offset/limit pagination helper returning a lightweight page object for templates."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session


@dataclass
class Page:
    items: List[Any]
    page: int
    per_page: int
    total: int
    pages: int = field(init=False)

    def __post_init__(self) -> None:
        self.pages = max(1, math.ceil(self.total / self.per_page)) if self.per_page else 1

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def first_item(self) -> int:
        return 0 if self.total == 0 else (self.page - 1) * self.per_page + 1

    @property
    def last_item(self) -> int:
        return min(self.total, self.page * self.per_page)

    @property
    def window(self) -> List[int]:
        start = max(1, self.page - 2)
        end = min(self.pages, self.page + 2)
        return list(range(start, end + 1))


def paginate(db: Session, stmt, *, page: int = 1, per_page: int = 10, scalars: bool = True) -> Page:
    """Run COUNT + LIMIT/OFFSET for a SELECT statement."""
    per_page = max(1, min(per_page, 100))
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    pages = max(1, math.ceil(total / per_page))
    page = max(1, min(int(page or 1), pages))
    result = db.execute(stmt.limit(per_page).offset((page - 1) * per_page))
    items = list(result.scalars().all()) if scalars else list(result.all())
    return Page(items=items, page=page, per_page=per_page, total=int(total))
