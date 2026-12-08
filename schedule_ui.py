"""Synchronized schedule controls above and below the calendar."""
from datetime import date, timedelta
import streamlit as st

POSITIONS = ('top', 'bottom')
FIELDS = ('group', 'week', 'teacher')


def _sync_filter(field, position):
    value = st.session_state[f'schedule_{position}_{field}']
    st.session_state[f'_schedule_{field}'] = value
    for other in POSITIONS:
        st.session_state[f'schedule_{other}_{field}'] = value


def _jump_to_week(week):
    st.session_state['_schedule_week'] = week
    for position in POSITIONS:
        st.session_state[f'schedule_{position}_week'] = week


def schedule_filters(groups, teachers, weeks, position, default_group=None, semester_start=date(2026, 8, 31)):
    options = {'group': ['Все'] + list(groups), 'week': list(range(1, weeks + 1)),
               'teacher': ['Все'] + list(teachers)}
    for field in FIELDS:
        key = f'_schedule_{field}'
        if st.session_state.get(key) not in options[field]:
            st.session_state[key] = default_group if field == 'group' and default_group in options[field] else options[field][0]
        # Only set this position here; the callback synchronizes the opposite one.
        st.session_state[f'schedule_{position}_{field}'] = st.session_state[key]
    with st.container(border=True):
        st.caption('Фильтры расписания' if position == 'top' else 'Фильтры расписания · внизу страницы')
        group_col, week_col, teacher_col = st.columns(3)
        for field, column, label in [('group', group_col, 'Группа'),
                                     ('week', week_col, 'Начало недели'),
                                     ('teacher', teacher_col, 'Преподаватель')]:
            formatter = (lambda value: (semester_start + timedelta(weeks=value - 1)).strftime('%d.%m.%Y')) if field == 'week' else str
            column.selectbox(label, options[field], format_func=formatter, key=f'schedule_{position}_{field}',
                             on_change=_sync_filter, args=(field, position))
        first, last = st.columns(2)
        first.button('Первая неделя', key=f'schedule_{position}_first',
                     on_click=_jump_to_week, args=(1,), disabled=st.session_state['_schedule_week'] == 1)
        last.button('Последняя неделя', key=f'schedule_{position}_last',
                    on_click=_jump_to_week, args=(weeks,), disabled=st.session_state['_schedule_week'] == weeks)
    return (st.session_state['_schedule_group'], st.session_state['_schedule_week'],
            st.session_state['_schedule_teacher'])
