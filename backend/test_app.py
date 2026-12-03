from uuid import UUID
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
import app as server


@pytest.fixture
def client():
    server.app.dependency_overrides.clear()
    with TestClient(server.app) as client:
        yield client
    server.app.dependency_overrides.clear()


def test_health_does_not_require_database(client):
    assert client.get('/health').json() == {'status': 'ok'}


def test_missing_token_never_connects_to_db(client, monkeypatch):
    connect = Mock(side_effect=AssertionError('DB must not be called'))
    monkeypatch.setattr(server.psycopg, 'connect', connect)
    assert client.get('/api/me').status_code == 401
    connect.assert_not_called()


def test_rejected_token_never_connects_to_db(client, monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'test-public-key')
    monkeypatch.setattr(server.httpx, 'get', Mock(return_value=Mock(status_code=401)))
    connect = Mock(side_effect=AssertionError('DB must not be called'))
    monkeypatch.setattr(server.psycopg, 'connect', connect)
    assert client.get('/api/me', headers={'Authorization': 'Bearer invalid'}).status_code == 401
    connect.assert_not_called()


@pytest.mark.parametrize('interests,completed', [([], False), ([{'id': 1, 'name': '과학'}], True)])
def test_onboarding_uses_authenticated_account(client, interests, completed):
    subject = UUID('00000000-0000-0000-0000-000000000001')
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'id': 7, 'display_name': '학생', 'timezone': 'Asia/Seoul'}
    connection.execute.return_value.fetchall.return_value = interests
    server.app.dependency_overrides[server.identity] = lambda: subject
    server.app.dependency_overrides[server.database] = lambda: connection
    response = client.get('/api/me')
    assert response.json()['onboarding_completed'] is completed
    assert connection.execute.call_args_list[0].args[1] == (subject,)
    assert connection.execute.call_args_list[1].args[1] == (7,)


def test_unknown_domain_does_not_delete_existing_interests(client):
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'id': 7}
    connection.execute.return_value.fetchall.return_value = []
    server.app.dependency_overrides[server.identity] = lambda: UUID(int=1)
    server.app.dependency_overrides[server.database] = lambda: connection
    assert client.put('/api/me/interests', json={'domain_ids': [999]}).status_code == 422
    assert not any('DELETE' in call.args[0] for call in connection.execute.call_args_list)
