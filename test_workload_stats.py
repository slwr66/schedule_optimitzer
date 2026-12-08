import pytest
from core import KINDS, EXCLUDED
from workload_stats import (infer_course, UNKNOWN_COURSE, prepare_workloads, summarize_groups,
                            compare_groups, subject_matrix, summarize_courses)


def row(group='ВТ-16', subject='Математика', teacher='T', **hours):
    return {'Группа': group, 'Семестр': 'осень', 'Предмет': subject, 'Преподаватель': teacher,
            **{k: hours.get(k, 0) for k in KINDS + EXCLUDED}}


@pytest.mark.parametrize('group,course', [('ВТ-25', '2-й курс'), ('ТММ-16-2', '1-й курс'),
                                         ('ВТМ-16', '1-й курс'), ('ЭФУ-61', '6-й курс'),
                                         ('ФДП-10', UNKNOWN_COURSE), ('custom', UNKNOWN_COURSE)])
def test_course_inference(group, course):
    assert infer_course(group) == course


def test_hours_subject_counts_and_zero_rows():
    rows = [row(**{'Лекц': 16, 'Практ': 32, 'Экз': 6}),
            row(teacher='U', **{'Лаб 1 пг': 16, 'Лаб 2 пг': 16}),
            row(subject='Пустой предмет'), row(subject='Зачётный предмет', **{'Зач': 2})]
    result = summarize_groups(prepare_workloads(rows), 16).iloc[0]
    assert result['Аудиторные часы'] == 80
    assert result['Прочие часы'] == 8
    assert result['Всего часов'] == 88
    assert result['Предметов'] == 2  # one subject across two teachers; excludes zero-only subject
    assert result['Преподавателей'] == 2
    assert result['Часов в неделю'] == 5


def test_comparison_ties_zero_baseline_and_course_overrides():
    frame = prepare_workloads([row('G'), row('H')], {'G': '3-й курс'})
    summary = summarize_groups(frame, 16)
    assert summary.loc[summary['Группа'] == 'G', 'Курс'].iloc[0] == '3-й курс'
    ranked, median = compare_groups(summary, 'Аудиторные часы')
    assert median == 0
    assert ranked['Минимум по выборке'].all()
    assert ranked['Отклонение, %'].isna().all()


def test_subject_matrix_aggregates_teachers_and_keeps_missing_groups():
    frame = prepare_workloads([row('G', **{'Лекц': 8}), row('G', teacher='U', **{'Практ': 4}),
                               row('H', subject='Физика', **{'Лекц': 6})])
    matrix = subject_matrix(frame, ['G', 'H', 'Zero'])
    assert matrix.loc['Математика', 'G'] == 12
    assert matrix.loc['Математика', 'H'] == 0
    assert matrix['Zero'].sum() == 0


def test_course_totals_and_comparison_median():
    summary = summarize_groups(prepare_workloads([row('ВТ-16', **{'Лекц': 10}),
                                                  row('ИТ-16', **{'Лекц': 30})]), 10)
    courses = summarize_courses(summary)
    assert courses.iloc[0]['Аудиторные часы'] == 40
    assert courses.iloc[0]['Медиана часов на группу'] == 20
    ranked, median = compare_groups(summary, 'Аудиторные часы')
    assert median == 20
    assert ranked.iloc[0]['Отклонение, %'] == -50
    with pytest.raises(ValueError):
        summarize_groups(prepare_workloads([row()]), 0)


def test_dashboard_zero_workload_and_empty_comparison(tmp_path):
    from streamlit.testing.v1 import AppTest
    rows = [row('ВТ-16'), row('ИТ-16')]
    script = f"from statistics_view import display_statistics\ndisplay_statistics({rows!r}, 16, 1, '2026–2027', {str(tmp_path)!r})"
    app = AppTest.from_string(script).run(timeout=30)
    assert not app.exception
    assert len(app.tabs) == 3
    app.toggle(key='stats_compare_all').set_value(False).run(timeout=30)
    app.multiselect(key='stats_comparison_groups').set_value([]).run(timeout=30)
    assert not app.exception
    assert any('Выберите хотя бы одну группу' in x.value for x in app.info)


def test_course_baselines_and_stable_group_colors():
    from workload_stats import compare_by_course, group_colors
    rows = [row('ВТ-16', **{'Лекц': 10}), row('ИТ-16', **{'Лекц': 30}),
            row('ВТ-25', **{'Лекц': 200}), row('ИТ-25', **{'Лекц': 400})]
    summary = summarize_groups(prepare_workloads(rows), 16)
    results = compare_by_course(summary, 'Аудиторные часы')
    assert [course for course, _, _ in results] == ['1-й курс', '2-й курс']
    assert [median for _, _, median in results] == [20, 300]
    for course, ranked, median in results:
        assert set(ranked['Курс']) == {course}
        assert set(ranked['Медиана выбранных групп курса']) == {median}
    colors = group_colors(summary['Группа'])
    assert colors == group_colors(reversed(summary['Группа'].tolist()))
    assert len(set(colors.values())) == 4
