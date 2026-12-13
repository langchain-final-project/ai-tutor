"""New classification tests use explicit fakes, never the developer's paid API."""

import pytest


@pytest.fixture(autouse=True)
def isolated_type_reviewer(monkeypatch):
    from app.tutor.type_fallback import TerraTypeReviewer

    def unavailable():
        raise RuntimeError('Type reviewer not configured in this test')

    monkeypatch.setattr(TerraTypeReviewer, 'from_env', staticmethod(unavailable))
