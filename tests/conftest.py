import pytest
from fastapi import Request
from backend.app import app
from backend.accounts import require_account


@pytest.fixture(autouse=True)
def account_test_double(request, monkeypatch):
    # Existing room tests isolate admission, not the external auth server.
    # Auth boundary tests opt out and exercise the actual dependency.
    if request.node.get_closest_marker('real_auth'):
        yield
        return
    async def account(req: Request):
        req.state.account_id = 'unit-test-account'
        return req.state.account_id
    async def proof(value):
        return None
    async def close(room_id):
        return None
    app.dependency_overrides[require_account] = account
    monkeypatch.setattr('backend.app.verify_room_proof', proof)
    monkeypatch.setattr('backend.app.delete_media_room', close)
    yield
    app.dependency_overrides.pop(require_account, None)
