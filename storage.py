import json
import sqlite3
from pathlib import Path

DB = Path(__file__).parent / 'state' / 'preferences.sqlite3'

def connection():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB, timeout=15)
    con.execute('CREATE TABLE IF NOT EXISTS preferences (teacher TEXT, semester TEXT, value TEXT, PRIMARY KEY(teacher,semester))')
    return con

def load(semester):
    with connection() as con:
        return {t:json.loads(v) for t,v in con.execute('SELECT teacher,value FROM preferences WHERE semester=?',(semester,))}

def save(teacher, semester, value):
    with connection() as con:
        con.execute('INSERT OR REPLACE INTO preferences VALUES (?,?,?)',(teacher,semester,json.dumps(value,ensure_ascii=False)))


def save_schedule(result):
    """Keep the last complete schedule across browser sessions and restarts."""
    if result.get('failed'):
        return
    import os
    import tempfile
    path = DB.parent / 'last_schedule.json'
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(result, output, ensure_ascii=False)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
        archive = path.parent / 'schedules'
        archive.mkdir(exist_ok=True)
        # Hash the fingerprint again so no user-controlled path can escape the archive.
        import hashlib
        archive_path = archive / (hashlib.sha256(result['fingerprint'].encode()).hexdigest() + '.json')
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=archive, delete=False) as copy:
            json.dump(result, copy, ensure_ascii=False)
            archive_temporary = Path(copy.name)
        try:
            os.replace(archive_temporary, archive_path)
        finally:
            archive_temporary.unlink(missing_ok=True)
    finally:
        temporary.unlink(missing_ok=True)


def load_schedule(fingerprint):
    import hashlib
    archived = DB.parent / 'schedules' / (hashlib.sha256(fingerprint.encode()).hexdigest() + '.json')
    path = archived if archived.exists() else DB.parent / 'last_schedule.json'
    try:
        result = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(result, dict) or result.get('fingerprint') != fingerprint or result.get('failed') != []:
        return None
    if not all(key in result for key in ('rows', 'statuses', 'semester', 'settings')):
        return None
    return result
