"""Import semester workloads and optimize exact lessons in each study week."""
import csv
import io
import hashlib
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from ortools.sat.python import cp_model

DAYS = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота']
KINDS = ['Лекц', 'Практ', 'Сем', 'Лаб раб', 'Лаб 1 пг', 'Лаб 2 пг']
EXCLUDED = ['К/р', 'К/п', 'Тек', 'Конс', 'Зач', 'Экз']


def parse_files(files):
    rows, seen, warnings = [], set(), []
    for name, raw in files:
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('cp1251')
        reader = csv.DictReader(io.StringIO(text), delimiter=';')
        required = ['Группа', 'Семестр', 'Предмет', 'Преподаватель'] + KINDS
        if not set(required).issubset(reader.fieldnames or []):
            raise ValueError(f'{name}: отсутствуют обязательные столбцы {required}')
        for n, row in enumerate(reader, 2):
            row = {k: (v or '').strip() for k, v in row.items() if k is not None}
            if not any(row.values()):
                continue
            for k in required[:4]:
                if not row.get(k):
                    raise ValueError(f'{name}, строка {n}: пустое поле {k}')
            for k in KINDS + EXCLUDED:
                try:
                    value = Decimal(row.get(k, '0').replace(',', '.') or '0')
                    if not value.is_finite() or value < 0 or value != int(value):
                        raise ValueError()
                    row[k] = int(value)
                except (InvalidOperation, ValueError, OverflowError):
                    raise ValueError(f'{name}, строка {n}: {k} должен содержать целые неотрицательные часы')
            key = tuple(str(row.get(k, '')) for k in required + EXCLUDED)
            if key in seen:
                warnings.append(f'{name}:{n}: точный дубль пропущен — {row["Предмет"]}')
                continue
            seen.add(key)
            row['Источник'] = f'{name}:{n}'
            row['id'] = hashlib.sha256(repr(key).encode()).hexdigest()[:16]
            rows.append(row)
    if not rows:
        raise ValueError('Нет строк нагрузки')
    return rows, warnings


def lessons_for_weeks(rows, weeks, hours=2):
    """Even fixed week distribution; final short lesson retains its actual hours."""
    result = [[] for _ in range(weeks)]
    for row in rows:
        for kind in KINDS:
            total = row[kind]
            count = (total + hours - 1) // hours
            offset = int(row['id'][:8], 16) % weeks
            for j in range(count):
                week = ((j * weeks // count) + offset) % weeks
                result[week].append(dict(id=f'{row["id"]}-{kind}-{j}',
                    Группа=row['Группа'], Преподаватель=row['Преподаватель'],
                    Предмет=row['Предмет'], Вид=kind,
                    Подгруппа=1 if kind == 'Лаб 1 пг' else 2 if kind == 'Лаб 2 пг' else 0,
                    Часы=min(hours, total-j*hours), Источник=row['Источник']))
    return result


def planning_conflicts(lessons, preferences, days=6, periods=6, max_daily=5, rooms=0):
    """Necessary capacity checks; an empty list does not prove feasibility."""
    teacher_load, group_load = defaultdict(int), defaultdict(int)
    for lesson in lessons:
        teacher_load[lesson['Преподаватель']] += 1
        members = {m['Группа'] for m in lesson.get('Участники', [{'Группа': lesson['Группа']}])}
        for group in members:
            for subgroup in ([lesson['Подгруппа']] if lesson['Подгруппа'] else [1, 2]):
                group_load[group, subgroup] += 1
    errors = []
    for teacher, count in sorted(teacher_load.items()):
        available = sum(preferences.get(teacher, {}).get(f'{d}:{p}', 'Можно') != 'Нельзя'
                        for d in range(days) for p in range(periods))
        if count > available:
            errors.append(f'Преподаватель {teacher}: нужно {count} пар, доступно {available} слотов '
                          f'({days} дн. × {periods} пар с учётом запретов). Не хватает {count - available}.')
    capacity = days * min(periods, max_daily)
    for (group, subgroup), count in sorted(group_load.items()):
        if count > capacity:
            errors.append(f'Группа {group}, подгруппа {subgroup}: нужно {count} пар, '
                          f'доступно {capacity} ({days} дн. × лимит {min(periods, max_daily)} пар). '
                          f'Не хватает {count - capacity}.')
    if rooms and len(lessons) > days * periods * rooms:
        errors.append(f'Аудитории: нужно {len(lessons)} занятий, доступно {days * periods * rooms} '
                      f'слотов ({rooms} ауд. × {days} дн. × {periods} пар).')
    return errors


def solve_week(lessons, preferences, days=6, periods=6, max_daily=5, rooms=0, seconds=5, group_gap_weight=100, teacher_gap_weight=100, late_weight=150):
    conflicts = planning_conflicts(lessons, preferences, days, periods, max_daily, rooms)
    if conflicts:
        return {'status': 'INFEASIBLE', 'rows': [], 'error': ' '.join(conflicts), 'conflicts': conflicts}
    model = cp_model.CpModel()
    teachers, groups, daily, room_slots = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    variables, costs = {}, []
    for i, lesson in enumerate(lessons):
        choices = []
        for d in range(days):
            for p in range(periods):
                preference = preferences.get(lesson['Преподаватель'], {}).get(f'{d}:{p}', 'Можно')
                if preference == 'Нельзя':
                    continue
                x = model.new_bool_var(f'x{i}_{d}_{p}')
                variables[i,d,p] = x
                choices.append(x)
                teachers[lesson['Преподаватель'],d,p].append(x)
                for member in lesson.get('Участники', [{'Группа': lesson['Группа']}]):
                    for subgroup in ([lesson['Подгруппа']] if lesson['Подгруппа'] else [1,2]):
                        groups[member['Группа'],subgroup,d,p].append(x)
                        daily[member['Группа'],subgroup,d].append(x)
                room_slots[d,p].append(x)
                # Preference dominates late-period tie breakers per lesson.
                costs.append(x * (0 if preference == 'Удобно' else 100 if preference == 'Можно' else 300))
                costs.append(x*p)
                costs.append(x * late_weight * max(0, p-3))
        if not choices:
            return {'status':'INFEASIBLE', 'error':f'Нет доступного времени: {lesson["Преподаватель"]}', 'rows':[]}
        model.add_exactly_one(choices)
    for bucket in list(teachers.values()) + list(groups.values()):
        model.add_at_most_one(bucket)
    for bucket in daily.values():
        model.add(sum(bucket) <= max_daily)
    if rooms:
        for bucket in room_slots.values():
            model.add(sum(bucket) <= rooms)
    gap_vars = {'group_gaps': [], 'teacher_gaps': []}
    for buckets, weight, metric in [(groups, group_gap_weight, 'group_gaps'), (teachers, teacher_gap_weight, 'teacher_gaps')]:
        entities = {key[:-2] for key in buckets}
        for entity in entities:
            for day in range(days):
                occupied = []
                for period in range(periods):
                    busy = model.new_bool_var(f'busy_{metric}_{entity}_{day}_{period}')
                    model.add(busy == sum(buckets.get((*entity, day, period), [])))
                    occupied.append(busy)
                for period in range(1, periods-1):
                    before = model.new_bool_var('before')
                    after = model.new_bool_var('after')
                    gap = model.new_bool_var('gap')
                    model.add_max_equality(before, occupied[:period])
                    model.add_max_equality(after, occupied[period+1:])
                    model.add(gap <= before)
                    model.add(gap <= after)
                    model.add(gap + occupied[period] <= 1)
                    model.add(gap >= before + after - occupied[period] - 1)
                    gap_vars[metric].append(gap)
                    costs.append(weight * gap)
    model.minimize(sum(costs))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = 8
    status = solver.solve(model)
    name = solver.status_name(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {'status':name, 'rows':[], 'error':'Ограничения несовместимы' if status == cp_model.INFEASIBLE else 'За отведённое время решение не найдено'}
    output = []
    for (i,d,p), x in variables.items():
        if solver.value(x):
            lesson = lessons[i]
            for member in lesson.get('Участники', [{}]):
                output.append({**lesson, **member, 'День':DAYS[d], 'Пара':p+1, 'Предпочтение':preferences.get(lesson['Преподаватель'],{}).get(f'{d}:{p}', 'Можно')})
    return {'status':name,'rows':output,'objective':solver.objective_value,'bound':solver.best_objective_bound, **{key:sum(solver.value(x) for x in values) for key,values in gap_vars.items()}, 'late_lessons':len({r['id'] for r in output if r['Пара'] > 4})}
