"""Read-only guest import from SarFTI SCS, including joint classes."""
import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor
from http.cookiejar import CookieJar

from core import KINDS, parse_files, lessons_for_weeks

BASE = 'http://scs.sarfti.ru'
TYPE_KIND = {'Лекция': 'Лекц', 'Практика': 'Практ', 'Семинар': 'Сем',
             'Лаб раб': 'Лаб раб', 'Лаб 1 пг': 'Лаб 1 пг', 'Лаб 2 пг': 'Лаб 2 пг'}


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = []
        elif tag in ('th', 'td'):
            self.cell = ''

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ('th', 'td') and self.cell is not None:
            if self.row is not None:
                self.row.append(self.cell.strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def table_rows(html):
    parser = Tables()
    parser.feed(html)
    return parser.rows


def parse_loads(html):
    header, rows = None, []
    for cells in table_rows(html):
        if cells[:5] == ['Кафедра', 'Группа', 'Семестр', 'Предмет', 'Преподаватель']:
            header = cells
        elif header and len(cells) == len(header):
            rows.append(dict(zip(header, cells)))
    if not rows:
        raise ValueError('SCS не вернул таблицу нагрузок. Возможно, изменился формат сайта.')
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=header, delimiter=';')
    writer.writeheader()
    writer.writerows(rows)
    data = output.getvalue()
    parse_files([('SCS.csv', data.encode('utf-8'))])
    return data


def parse_streams(html):
    streams, current, found = [], [], False
    for cells in table_rows(html):
        if cells == ['Кафедра', 'Группа', 'Семестр', 'Предмет', 'Преподаватель', 'Часы', 'Осталось', 'Тип потока']:
            found = True
            if current:
                streams.append(current)
            current = []
        elif found and len(cells) == 8:
            current.append(dict(zip(['department', 'group', 'semester', 'subject', 'teacher', 'hours', 'remaining', 'kind'], cells)))
    if current:
        streams.append(current)
    if not found:
        raise ValueError('SCS не вернул таблицу объединённых потоков.')
    return streams


def fetch_snapshot():
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    def read(path, data):
        with opener.open(BASE + path, urlencode(data).encode(), timeout=45) as response:
            return response.read().decode('utf-8-sig')
    read('/login/index', {'guest': 'Войти как Гость'})
    filters = {'group': '-1', 'semester': '-1', 'show': 'Показать'}
    csv_data = parse_loads(read('/load/printT', filters))
    streams = parse_streams(read('/thread/printT', filters))
    return {'csv': csv_data, 'streams': streams,
            'fetched_at': datetime.now(timezone.utc).isoformat()}


def snapshot_rows(snapshot):
    return parse_files([('SCS.csv', snapshot['csv'].encode('utf-8'))])


def build_lessons(rows, streams, weeks, hours=2):
    """Subtract joint hours from each member, then schedule each joint class once."""
    residual = [dict(row) for row in rows]
    index = defaultdict(list)
    for row in residual:
        index[row['Группа'], row['Семестр'], row['Предмет'], row['Преподаватель']].append(row)
    joint = []
    semesters = {row['Семестр'] for row in rows}
    for number, members in enumerate(streams):
        first = members[0]
        kind = TYPE_KIND.get(first['kind'])
        if not kind or first['semester'] not in semesters:
            continue
        amounts = {int(m['hours']) for m in members}
        if amounts == {0}:
            continue
        if len(amounts) != 1 or any((m['semester'], m['teacher'], m['kind']) != (first['semester'], first['teacher'], first['kind']) for m in members):
            raise ValueError(f'Поток {number + 1}: неодинаковые часы, преподаватель или тип. Требуется проверка данных SCS.')
        amount = amounts.pop()
        member_rows = []
        keys = set()
        for member in members:
            key = (member['group'], member['semester'], member['subject'], member['teacher'])
            candidates = index.get(key, [])
            if key in keys or len(candidates) != 1 or candidates[0][kind] < amount:
                raise ValueError(f'Поток {number + 1}: не удалось сопоставить нагрузку {member["group"]}, {member["subject"]}. Автоматический расчёт остановлен.')
            keys.add(key)
            member_rows.append(candidates[0])
        for row in member_rows:
            row[kind] -= amount
        entry = dict(member_rows[0])
        entry.update({k: amount if k == kind else 0 for k in KINDS})
        entry['id'] = hashlib.sha256(json.dumps(members, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
        entry['Участники'] = [{'Группа': r['Группа'], 'Предмет': r['Предмет'], 'Источник': r['Источник']} for r in member_rows]
        joint.append(entry)
    result = lessons_for_weeks(residual, weeks, hours)
    for entry in joint:
        for week, lessons in enumerate(lessons_for_weeks([entry], weeks, hours)):
            for lesson in lessons:
                lesson['Участники'] = entry['Участники']
                result[week].append(lesson)
    return result
