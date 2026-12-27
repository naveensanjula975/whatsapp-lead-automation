"""Firebase Authentication adapter."""

from typing import Any

from firebase_admin import auth
from firebase_admin.exceptions import FirebaseError

from app.core.errors import RetryableError, Unauthenticated
from app.modules.identity.models import Principal


class FirebaseAuth:
    def __init__(self, app: Any, *, check_revoked: bool) -> None:
        self._app = app
        self._check_revoked = check_revoked

    def verify(self, token: str) -> Principal:
        try:
            claims = auth.verify_id_token(token, app=self._app, check_revoked=self._check_revoked)
        except (
            ValueError,
            auth.InvalidIdTokenError,  # also covers expired and revoked tokens
            auth.UserDisabledError,
            auth.UserNotFoundError,
        ) as exc:
            raise Unauthenticated("Sign in again to continue") from exc
        except FirebaseError as exc:
            # Firebase itself failed, which says nothing about the token. Do not sign people out.
            raise RetryableError("firebase_auth_unavailable") from exc
        return Principal(
            uid=claims["uid"],
            email=claims.get("email"),
            name=claims.get("name"),
            email_verified=bool(claims.get("email_verified")),
            is_super_admin=claims.get("super_admin") is True,
        )

    def revoke_sessions(self, uid: str) -> None:
        auth.revoke_refresh_tokens(uid, app=self._app)

    def set_disabled(self, uid: str, disabled: bool) -> None:
        auth.update_user(uid, disabled=disabled, app=self._app)
        if disabled:
            auth.revoke_refresh_tokens(uid, app=self._app)
