"""Shared API dependencies, pagination and response models."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Query, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlmodel import Session

from app.database import Database, lock_writes
from app.services import auth
from app.services.validation import require


class ErrorInfo(BaseModel):
    message: str
    details: list[dict[str, Any]] | None = None


class PageInfo(BaseModel):
    page: int
    page_size: int
    total: int


class Result(BaseModel):
    success: bool = True
    data: Any = None
    error: ErrorInfo | None = None
    meta: PageInfo | None = None


@dataclass
class Page:
    page: Annotated[int, Query(ge=1)] = 1
    page_size: Annotated[int, Query(ge=1, le=100)] = 25

    def result(self, items: list) -> Result:
        offset = (self.page - 1) * self.page_size
        return Result(
            data=items[offset : offset + self.page_size],
            meta=PageInfo(page=self.page, page_size=self.page_size, total=len(items)),
        )


def get_db(request: Request) -> Iterator[Database]:
    with Session(request.app.state.engine) as session:
        yield Database(session)


Store = Annotated[Database, Depends(get_db)]
Pagination = Annotated[Page, Depends()]
Token = Annotated[
    HTTPAuthorizationCredentials | None,
    Security(HTTPBearer(auto_error=False)),
]


@dataclass
class Identity:
    user: dict
    password_hash: str
    token: str

    @property
    def actor(self) -> int:
        return self.user["id"]

    def allow(self, *roles: str) -> None:
        require(
            self.user["role"] in roles, "У вашей роли нет доступа к этой операции.", 403
        )


def identify(db: Store, credentials: Token) -> Identity:
    require(credentials is not None, "Войдите в систему.", 401)
    token = credentials.credentials
    user, password_hash = auth.authenticate(db, token)
    return Identity(user, password_hash, token)


@dataclass
class WriteContext:
    db: Database
    identity: Identity

    @property
    def actor(self) -> int:
        return self.identity.actor

    def allow(self, *roles: str) -> None:
        self.identity.allow(*roles)

    def done(self, value: Any) -> Result:
        self.db.session.commit()
        return Result(data=value)


def start_write(db: Store, credentials: Token) -> WriteContext:
    lock_writes(db)
    return WriteContext(db, identify(db, credentials))


Reader = Annotated[Identity, Depends(identify)]
Writer = Annotated[WriteContext, Depends(start_write)]
