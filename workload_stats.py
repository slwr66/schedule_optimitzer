"""Statistics of planned workload; no inference about completed teaching."""
import re
import pandas as pd
from core import KINDS, EXCLUDED

UNKNOWN_COURSE = 'Курс не определён'
COURSES = [f'{n}-й курс' for n in range(1, 7)] + [UNKNOWN_COURSE]


def infer_course(group):
    """The first digit after a hyphen is a local convention, not a registry."""
    if group.split('-')[0] in {'ФДП', 'ВЧ', 'ВО', 'СПО', 'П'}:
        return UNKNOWN_COURSE
    matches = re.findall(r'-(\d)', group)
    # A trailing subgroup number must not become a second course number.
    first = matches[0] if matches else None
    return f'{first}-й курс' if first and first in '123456' else UNKNOWN_COURSE


def prepare_workloads(rows, overrides=None):
    overrides = overrides or {}
    entries = []
    for row in rows:
        entry = dict(row)
        entry['Предмет'] = re.sub(r'\s+', ' ', row['Предмет']).strip()
        for kind in KINDS + EXCLUDED:
            entry[kind] = int(row.get(kind, 0))
        entry['Аудиторные часы'] = sum(entry[k] for k in KINDS)
        entry['Прочие часы'] = sum(entry[k] for k in EXCLUDED)
        entry['Всего часов'] = entry['Аудиторные часы'] + entry['Прочие часы']
        entry['Лекции'] = entry['Лекц']
        entry['Практики и семинары'] = entry['Практ'] + entry['Сем']
        entry['Лабораторные'] = entry['Лаб раб'] + entry['Лаб 1 пг'] + entry['Лаб 2 пг']
        course = overrides.get(row['Группа'], infer_course(row['Группа']))
        entry['Курс'] = course if course in COURSES else UNKNOWN_COURSE
        entry['Направление'] = row['Группа'].split('-')[0]
        entries.append(entry)
    return pd.DataFrame(entries)


def summarize_groups(frame, weeks):
    if weeks <= 0:
        raise ValueError('Число учебных недель должно быть положительным')
    metadata = frame[['Группа', 'Курс', 'Направление']].drop_duplicates('Группа')
    numeric = ['Аудиторные часы', 'Прочие часы', 'Всего часов', 'Лекции',
               'Практики и семинары', 'Лабораторные']
    result = metadata.merge(frame.groupby('Группа', as_index=False)[numeric].sum(), on='Группа')
    active = frame[frame['Всего часов'] > 0]
    counts = active.groupby('Группа').agg(Предметов=('Предмет', 'nunique'),
                                         Преподавателей=('Преподаватель', 'nunique')).reset_index()
    result = result.merge(counts, on='Группа', how='left')
    for column in ['Предметов', 'Преподавателей']:
        result[column] = result[column].fillna(0).astype(int)
    result['Часов в неделю'] = (result['Аудиторные часы'] / weeks).round(2)
    return result.sort_values(['Курс', 'Группа']).reset_index(drop=True)


def compare_groups(summary, metric):
    """All ties are retained. The baseline is the selected groups' median."""
    result = summary.copy()
    median = float(result[metric].median())
    result['Отклонение от медианы'] = (result[metric] - median).round(2)
    result['Отклонение, %'] = ((result[metric] / median - 1) * 100).round(1) if median else float('nan')
    result['Минимум по выборке'] = result[metric].eq(result[metric].min())
    return result.sort_values([metric, 'Группа']).reset_index(drop=True), median


def subject_matrix(frame, groups):
    active = frame[(frame['Группа'].isin(groups)) & (frame['Всего часов'] > 0)]
    if active.empty:
        return pd.DataFrame(columns=list(groups))
    return active.pivot_table(index='Предмет', columns='Группа', values='Аудиторные часы',
                              aggfunc='sum', fill_value=0).reindex(columns=list(groups), fill_value=0)


def summarize_courses(summary):
    return summary.groupby('Курс', as_index=False).agg(
        Групп=('Группа', 'size'),
        **{'Аудиторные часы': ('Аудиторные часы', 'sum'),
           'Медиана часов на группу': ('Аудиторные часы', 'median'),
           'Среднее число предметов': ('Предметов', 'mean')}
    ).round(1)


def group_colors(groups):
    """Stable per-semester colours, independent of filters or selection order."""
    import colorsys
    return {
        group: '#%02x%02x%02x' % tuple(round(c * 255) for c in colorsys.hls_to_rgb(
            (index * 0.61803398875 + 0.08) % 1, .66, .48))
        for index, group in enumerate(sorted(set(groups)))
    }


def compare_by_course(summary, metric):
    """Compute each baseline using only selected groups from the same course."""
    comparisons = []
    for course in COURSES:
        cohort = summary[summary['Курс'] == course]
        if not cohort.empty:
            ranked, median = compare_groups(cohort, metric)
            ranked['Медиана выбранных групп курса'] = median
            comparisons.append((course, ranked, median))
    return comparisons
