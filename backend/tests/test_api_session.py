"""A change must be committed before the client is told it succeeded."""

import unittest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.database import get_db
from app.main import app
from app.models.enums import Role, UserStatus


def session_dependencies(dependant):
    for dependency in dependant.dependencies:
        if dependency.call is get_db:
            yield dependency
        yield from session_dependencies(dependency)


def api_routes(routes):
    """Every APIRoute, however deeply its router is nested."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        for attribute in ("routes", "original_router"):
            nested = getattr(route, attribute, None)
            yield from api_routes(getattr(nested, "routes", nested) or [])


class CommitBeforeResponse(unittest.TestCase):
    def test_every_route_commits_before_responding(self):
        checked = 0
        for route in api_routes(app.routes):
            for dependency in session_dependencies(route.dependant):
                checked += 1
                with self.subTest(route.path):
                    self.assertEqual(dependency.scope, "function", "use DbSession")
        self.assertGreater(checked, 20)

    def test_failed_commit_is_not_reported_as_success(self):
        async def failing_commit():
            yield SimpleNamespace()
            raise RuntimeError("commit failed")

        user = SimpleNamespace(
            id=uuid.uuid4(), email="a@example.com", full_name=None, role=Role.USER,
            status=UserStatus.APPROVED, last_login_at=None, preferences={},
            created_at=datetime.now(timezone.utc),
        )
        app.dependency_overrides = {get_db: failing_commit, get_current_user: lambda: user}
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app, raise_server_exceptions=False)
        response = client.patch("/api/v1/auth/me/preferences", json={"preferences": {}})
        self.assertEqual(response.status_code, 500)


if __name__ == "__main__":
    unittest.main()
