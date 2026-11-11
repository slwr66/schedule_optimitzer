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
