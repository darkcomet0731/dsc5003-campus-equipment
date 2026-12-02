"""Export the integrated HTTP API without connecting to a database."""
import json
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'backend'))

from app.core.config import Settings
from app.main import create_app


if __name__ == '__main__':
    settings = Settings(database_url='postgresql+psycopg://unused@127.0.0.1/unused',
        jwt_secret_key=secrets.token_urlsafe(48))
    app = create_app(settings=settings)
    try:
        target = ROOT/'docs/openapi.json'
        target.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Exported {len(app.openapi()["paths"])} paths to {target}')
    finally:
        app.state.session_factory.kw['bind'].dispose()
