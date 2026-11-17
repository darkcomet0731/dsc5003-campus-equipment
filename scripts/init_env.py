"""Create a local .env with a random JWT key; preserve existing files."""
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent.parent
destination = ROOT / 'backend/.env'
template = (ROOT / 'backend/.env.example').read_text(encoding='utf-8')
if destination.exists():
    raise SystemExit('backend/.env 已存在，未覆盖；请检查其中的 DATABASE_URL。')
content = template.replace('replace_this_with_a_random_secret_of_at_least_32_characters', secrets.token_urlsafe(48))
destination.write_text(content, encoding='utf-8')
print('已生成 backend/.env 和随机 JWT 密钥。请按 B 的连接配置修改 DATABASE_URL。')
