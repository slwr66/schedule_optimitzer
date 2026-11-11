"""Administrator utility: create private teacher keys without replacing existing keys."""
import json
import os
import secrets
from pathlib import Path
from core import parse_files
root=Path(__file__).parent
rows,_=parse_files([(p.name,p.read_bytes()) for p in (root/'data').glob('*.csv')])
state=root/'state'
state.mkdir(exist_ok=True)
path=state/'teacher_tokens.json'
keys=json.loads(path.read_text()) if path.exists() else {}
for teacher in sorted({r['Преподаватель'] for r in rows}):
    keys.setdefault(teacher,secrets.token_urlsafe(24))
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
with os.fdopen(fd,'w') as f:json.dump(keys,f,ensure_ascii=False,indent=2)
print(f'Персональные ключи сохранены: {path}. Выдавайте каждому преподавателю только его ключ.')
