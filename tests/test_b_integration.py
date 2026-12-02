import logging

from app.core.config import Settings
from app.main import create_app


def test_frontend_cors_preflight(client):
    response = client.options('/reservations', headers={
        'Origin': 'http://localhost:5173', 'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'Authorization,Content-Type',
    })
    assert response.status_code == 200
    assert response.headers['access-control-allow-origin'] == 'http://localhost:5173'
    assert client.options('/reservations', headers={
        'Origin': 'https://untrusted.invalid', 'Access-Control-Request-Method': 'POST',
    }).status_code == 400


def test_requests_logged_without_credentials(client, caplog):
    with caplog.at_level(logging.INFO, logger='app'):
        response = client.post('/auth/login', json={'email': 'admin@example.invalid', 'password': 'PRIVATE_PASSWORD'})
    assert response.status_code == 401
    assert response.headers['x-request-id']
    assert 'POST' in caplog.text and '/auth/login' in caplog.text and '401' in caplog.text
    assert 'PRIVATE_PASSWORD' not in caplog.text and 'admin@example.invalid' not in caplog.text


def test_only_one_login_registration_and_legacy_flag(settings, factory):
    app = create_app(settings=settings, session_factory=factory)
    assert list(app.openapi()['paths']).count('/auth/login') == 1
    without_auth = create_app(settings=settings, session_factory=factory, include_auth_reference=False)
    assert '/auth/login' not in without_auth.openapi()['paths']
    assert '/reservations' in without_auth.openapi()['paths']
