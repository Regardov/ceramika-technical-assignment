"""Authentication and the current user's session."""

from fastapi import APIRouter

from app.api.common import Reader, Result, Store, Writer
from app.api.schemas import Login, PasswordChange
from app.database import lock_writes
from app.services import auth

router = APIRouter(tags=["Авторизация"])


@router.get("/health")
def health(db: Store) -> Result:
    db.execute("SELECT 1")
    return Result(data={"status": "online"})


@router.post("/login")
def login(payload: Login, db: Store) -> Result:
    lock_writes(db)
    result = auth.login(db, payload.as_data())
    db.session.commit()
    return Result(data=result)


@router.get("/me")
def profile(identity: Reader) -> Result:
    return Result(data=identity.user)


@router.post("/logout")
def logout(ctx: Writer) -> Result:
    return ctx.done(auth.logout(ctx.db, ctx.identity.token))


@router.post("/password")
def change_password(payload: PasswordChange, ctx: Writer) -> Result:
    return ctx.done(
        auth.change_password(
            ctx.db,
            ctx.actor,
            ctx.identity.token,
            ctx.identity.password_hash,
            payload.as_data(),
        )
    )
