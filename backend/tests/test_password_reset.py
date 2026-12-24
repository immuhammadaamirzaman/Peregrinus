"""Reset links work once, reveal nothing, and end every existing session."""

import asyncio
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from app.config import settings
from app.core.exceptions import AuthenticationError
from app.core.ratelimit import limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.database import get_db
from app.main import app
from app.models.enums import Role, UserStatus
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services import auth_service, email_service

OLD, NEW = "old-password-123", "new-password-456"


class FakeSession:
    """Just enough of a session for one user and their latest refresh token."""

    def __init__(self, user: User) -> None:
        self.user = user
        self.refresh_token: RefreshToken | None = None

    async def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        return self.refresh_token if entity is RefreshToken else self.user

    async def execute(self, statement):
        if statement.is_delete:  # clearing out expired refresh tokens
            return None
        # The only lookup by email: honour the address it asks for.
        email = statement.compile().params["email_1"]
        found = self.user if email == self.user.email else None
        return SimpleNamespace(scalar_one_or_none=lambda: found)

    async def get(self, _model, user_id):
        return self.user if user_id == self.user.id else None

    def add(self, row):
        self.refresh_token = row

    async def flush(self):
        pass

    async def refresh(self, _row, **_options):
        pass


class PasswordTestCase(unittest.TestCase):
    def setUp(self):
        self.user = User(
            id=uuid.uuid4(), email="user@example.com", hashed_password=hash_password(OLD),
            role=Role.USER, status=UserStatus.APPROVED, preferences={},
            created_at=datetime.now(timezone.utc),
        )
        self.session = FakeSession(self.user)
        app.dependency_overrides = {get_db: lambda: self.session}
        self.addCleanup(app.dependency_overrides.clear)
        for name, value in {
            "smtp_host": "smtp.example.com", "mail_from": "DataMovers <no-reply@example.com>",
            "frontend_url": "https://app.example.com/",
        }.items():
            self.patch(settings, name, value)
        self.patch(limiter, "enabled", False)
        limiter.reset()
        self.sent = self.patch(email_service, "_send")
        self.client = TestClient(app)

    def patch(self, target, name, *value):
        patcher = mock.patch.object(target, name, *value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def post(self, path, body=None, token=None, **headers):
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.client.post(f"/api/v1{path}", json=body, headers=headers)

    def access_token(self):
        return create_access_token(self.user.id, self.user.hashed_password)

    def me(self, token):
        return self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    def reset_token(self, lifetime=timedelta(minutes=5)):
        return auth_service.build_reset_link(self.user, lifetime).partition("#token=")[2]


class ForgotPassword(PasswordTestCase):
    def ask(self, email="user@example.com", **headers):
        return self.post("/auth/forgot-password", {"email": email}, **headers)

    def test_unknown_and_inactive_accounts_get_the_same_answer_but_no_email(self):
        known = self.ask(" User@Example.com ")
        self.assertEqual(self.sent.call_count, 1)
        unknown = self.ask("nobody@example.com")
        self.user.status = UserStatus.DISABLED
        disabled = self.ask()
        self.assertEqual(self.sent.call_count, 1)
        for response in (known, unknown, disabled):
            self.assertEqual((response.status_code, response.content), (204, b""))

    def test_link_ignores_the_host_header(self):
        self.ask(Host="evil.example")
        self.assertTrue(
            self.sent.call_args.kwargs["link"].startswith(
                "https://app.example.com/reset-password#token="
            )
        )

    def test_one_inbox_cannot_be_flooded(self):
        for _ in range(6):
            self.assertEqual(self.ask().status_code, 204)
        self.assertEqual(self.sent.call_count, 3)

    def test_says_so_when_email_is_not_set_up(self):
        self.patch(settings, "smtp_host", "")
        for email in ("user@example.com", "nobody@example.com"):
            self.assertEqual(self.ask(email).status_code, 503)


class ResetPassword(PasswordTestCase):
    def reset(self, token, password=NEW):
        return self.post("/auth/reset-password", {"token": token, "password": password})

    def test_a_link_works_once_and_voids_the_others(self):
        first, second = self.reset_token(), self.reset_token()
        self.assertEqual(self.reset(first).status_code, 204)
        self.assertTrue(verify_password(NEW, self.user.hashed_password))
        for token in (first, second):
            self.assertEqual(self.reset(token, "another-password-789").status_code, 400)
        self.assertTrue(verify_password(NEW, self.user.hashed_password))

    def test_bad_links_are_refused(self):
        expired = self.reset_token(timedelta(seconds=-1))
        for token in ("nonsense", expired, self.access_token(), self.reset_token()[:-4] + "AAAA"):
            with self.subTest(token[:12]):
                self.assertEqual(self.reset(token).status_code, 400)
        valid = self.reset_token()
        self.assertEqual(self.reset(valid, "short").status_code, 422)
        self.user.status = UserStatus.DISABLED
        self.assertEqual(self.reset(valid).status_code, 400)
        self.assertTrue(verify_password(OLD, self.user.hashed_password))

    def test_a_reset_token_is_not_a_session(self):
        self.assertEqual(self.me(self.reset_token()).status_code, 401)

    def test_every_session_ends(self):
        access = self.access_token()
        session = asyncio.run(auth_service._issue_session(self.session, self.user))
        self.session.refresh_token.revoked = False
        self.assertEqual(self.me(access).status_code, 200)
        self.reset(self.reset_token())
        self.assertEqual(self.me(access).status_code, 401)
        with self.assertRaises(AuthenticationError):
            asyncio.run(auth_service.refresh_tokens(self.session, session.refresh_token))


class ChangePassword(PasswordTestCase):
    def change(self, current, new, token):
        body = {"current_password": current, "new_password": new}
        return self.post("/auth/change-password", body, token)

    def test_needs_the_current_password_and_a_different_new_one(self):
        token = self.access_token()
        self.assertEqual(self.change("wrong-password", NEW, token).status_code, 422)
        self.assertEqual(self.change(OLD, OLD, token).status_code, 422)
        self.assertEqual(self.change(OLD, NEW, None).status_code, 401)
        self.assertTrue(verify_password(OLD, self.user.hashed_password))

    def test_only_this_session_continues(self):
        before = self.access_token()
        response = self.change(OLD, NEW, before)
        self.assertEqual(response.status_code, 200)
        self.assertIn("dm_refresh_token", response.cookies)
        self.assertEqual(self.me(before).status_code, 401)
        self.assertEqual(self.me(response.json()["access_token"]).status_code, 200)


class AdminLink(PasswordTestCase):
    def create(self, user_id):
        return self.post(f"/users/{user_id}/password-reset-link", token=self.access_token())

    def test_only_admins_and_never_for_themselves(self):
        self.assertEqual(self.create(self.user.id).status_code, 403)
        self.user.role = Role.ADMIN
        self.assertEqual(self.create(self.user.id).status_code, 409)
        self.assertEqual(self.create(uuid.uuid4()).status_code, 404)


class Email(unittest.TestCase):
    def send(self, security="starttls", **client):
        smtp = mock.MagicMock(**client)
        smtp.__enter__.return_value = smtp
        values = {
            "smtp_host": "smtp.example.com", "smtp_security": security, "smtp_username": "u",
            "smtp_password": "p", "mail_from": "DataMovers <no-reply@example.com>",
        }
        with mock.patch.multiple(settings, **values), mock.patch("smtplib.SMTP", return_value=smtp):
            email_service.send_reset_link("user@example.com", "https://app/reset-password#token=a.b")
        return smtp

    def test_message_carries_the_link(self):
        smtp = self.send()
        smtp.starttls.assert_called_once()
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"], "user@example.com")
        for kind in ("plain", "html"):
            with self.subTest(kind):
                body = message.get_body((kind,)).get_content()
                self.assertIn("https://app/reset-password#token=a.b", body)

    def test_nothing_is_sent_without_tls(self):
        with self.assertLogs(email_service.logger, "ERROR"):
            smtp = self.send(**{"starttls.side_effect": OSError("no TLS")})
        smtp.login.assert_not_called()
        smtp.send_message.assert_not_called()


if __name__ == "__main__":
    unittest.main()
