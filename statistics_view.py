"""Workload dashboard in the application's HelioGeo visual language."""
import json
from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st
from workload_stats import (COURSES, UNKNOWN_COURSE, prepare_workloads, summarize_groups,
                            subject_matrix, summarize_courses, compare_by_course, group_colors)

ACCENT = '#91b9aa'


def chart_view(chart, description):
    chart = (chart.configure(background='#1c1c1c')
             .configure_view(stroke=None)
             .configure_axis(labelColor='#b5b5b5', titleColor='#b5b5b5', gridColor='#333333',
                             domainColor='#555555', labelFontSize=12, titleFontSize=12,
                             titleFontWeight=400)
             .configure_legend(labelColor='#b5b5b5', titleColor='#b5b5b5', orient='bottom')
             .configure_title(color='#e6e6e6', anchor='start', fontSize=14))
    st.altair_chart(chart, width='stretch', theme=None, alt=description)


def display_statistics(rows, weeks, semester_number, academic_year, root):
    st.subheader(f'Статистика нагрузки · {semester_number}-й семестр · {academic_year}')
    st.caption('План семестра по данным нагрузок. Выберите курс, затем группы для сравнения.')
    st.info('Здесь сравнивается запланированная нагрузка. Меньше часов или предметов не означает '
            'отставание: для фактического прогресса нужны проведённые занятия и учебный план. '
            'Сравнивайте группы одного курса и направления.')
    mapping_path = Path(root) / 'state' / 'group_courses.json'
    try:
        overrides = json.loads(mapping_path.read_text()) if mapping_path.exists() else {}
        if not isinstance(overrides, dict):
            overrides = {}
    except (OSError, ValueError):
        overrides = {}
    frame = prepare_workloads(rows, overrides)
    summary = summarize_groups(frame, weeks)

    with st.expander('Как считаем часы и определяем курс'):
        st.write('Курс предварительно определяется по первой цифре после дефиса: ВТ-25 → 2-й курс. '
                 'Для подготовительных и специальных групп курс автоматически не назначается. '
                 'Если обозначение отличается, исправьте его в таблице и сохраните.')
        st.caption('Часы суммируются из нагрузок. Лабораторные подгрупп и строки разных преподавателей '
                   'учитываются отдельно; это не часы одного студента. Предмет считается один раз на группу '
                   'при ненулевых часах любого вида. «Прочие часы» — экзамены, зачёты, консультации и другие '
                   'виды вне обычных пар. Потоки не вычитаются: для каждой группы сохраняется её план.')
        mapping = st.data_editor(summary[['Группа', 'Курс']], hide_index=True,
                                 disabled=['Группа'], key='stats_course_editor',
                                 column_config={'Курс': st.column_config.SelectboxColumn('Курс', options=COURSES, required=True)})
        if st.button('Сохранить курсы групп', key='stats_save_courses'):
            mapping_path.parent.mkdir(exist_ok=True)
            temporary = mapping_path.with_suffix('.tmp')
            overrides.update(dict(zip(mapping['Группа'], mapping['Курс'])))
            temporary.write_text(json.dumps(overrides, ensure_ascii=False))
            temporary.replace(mapping_path)
            st.rerun()

    left, right = st.columns(2)
    available_courses = [c for c in COURSES if c in set(summary['Курс'])]
    courses = left.multiselect('Курсы', available_courses, default=available_courses, key='stats_courses')
    directions = right.multiselect('Направления / шифры групп', sorted(summary['Направление'].unique()),
                                   key='stats_directions', placeholder='Все направления')
    scoped = summary[summary['Курс'].isin(courses)]
    if directions:
        scoped = scoped[scoped['Направление'].isin(directions)]
    if scoped.empty:
        st.info('Нет групп для выбранных курсов и направлений. Измените фильтры.')
        return
    scope_frame = frame[frame['Группа'].isin(scoped['Группа'])]
    a, b, c, d = st.columns(4)
    a.metric('Групп в выборке', len(scoped))
    b.metric('Аудиторных часов', f"{scoped['Аудиторные часы'].sum():,.0f}".replace(',', ' '))
    c.metric('Разных предметов', scope_frame.loc[scope_frame['Всего часов'] > 0, 'Предмет'].nunique())
    d.metric('Медиана часов на группу', f"{scoped['Аудиторные часы'].median():,.0f}".replace(',', ' '))

    overview, comparison, subjects = st.tabs(['Обзор курсов', 'Сравнение групп', 'Предметы и программа'])
    with overview:
        st.subheader('Объём нагрузки по курсам')
        course_table = summarize_courses(scoped)
        cols = st.columns(2)
        with cols[0]:
            chart_view(alt.Chart(course_table).mark_bar(color=ACCENT, size=32).encode(
                x=alt.X('Курс:N', sort=COURSES, axis=alt.Axis(labelAngle=-25), title=None),
                y=alt.Y('Медиана часов на группу:Q', title='Аудиторные часы на группу · медиана'),
                tooltip=['Курс', 'Групп', 'Медиана часов на группу', 'Среднее число предметов']
            ).properties(height=260), 'Медианный объём аудиторных часов одной группы по каждому курсу')
        with cols[1]:
            chart_view(alt.Chart(course_table).mark_bar(color='#9bafc1', size=32).encode(
                x=alt.X('Курс:N', sort=COURSES, axis=alt.Axis(labelAngle=-25), title=None),
                y=alt.Y('Аудиторные часы:Q', title='Аудиторные часы всех групп курса'),
                tooltip=['Курс', 'Групп', 'Аудиторные часы']
            ).properties(height=260), 'Сумма часов всех групп курса; зависит от числа групп')
        st.caption('Левый график позволяет сравнить типичный объём одной группы; правый показывает общий '
                   'объём курса и зависит от числа групп. Число предметов в таблице усреднено по группам.')
        st.dataframe(course_table, hide_index=True, width='stretch')
        st.subheader('Разброс нагрузки между группами')
        histogram = alt.Chart(scoped).mark_bar(color=ACCENT, binSpacing=2).encode(
            x=alt.X('Аудиторные часы:Q', bin=alt.Bin(maxbins=14), title='Аудиторные часы за семестр'),
            y=alt.Y('count():Q', title='Число групп', axis=alt.Axis(tickMinStep=1)),
            tooltip=[alt.Tooltip('Аудиторные часы:Q', bin=True, title='Интервал часов'), alt.Tooltip('count():Q', title='Групп')])
        chart_view(histogram.properties(height=220), 'Гистограмма распределения аудиторной нагрузки групп')

    with comparison:
        st.subheader('Какие группы сравнить')
        options = scoped['Группа'].tolist()
        use_all = st.toggle('Все группы выбранных курсов и направлений', value=True, key='stats_compare_all')
        key = 'stats_comparison_groups'
        if use_all:
            chosen = options
            st.session_state[key] = chosen
            st.caption(f'Сравниваем {len(chosen)} групп. Измените курсы и направления выше или отключите переключатель для ручного выбора.')
        else:
            if key not in st.session_state:
                st.session_state[key] = options[:4]
            else:
                st.session_state[key] = [g for g in st.session_state[key] if g in options]
            chosen = st.multiselect('Группы для сравнения', options, key=key)
        if not chosen:
            st.info('Выберите хотя бы одну группу для сравнения.')
        else:
            chosen_summary = scoped[scoped['Группа'].isin(chosen)]
            metric = st.selectbox('Сравнивать по', ['Аудиторные часы', 'Предметов', 'Всего часов', 'Часов в неделю'], key='stats_metric')
            colors = group_colors(summary['Группа'])
            color_scale = alt.Scale(domain=list(colors), range=list(colors.values()))
            upper = max(1.0, float(chosen_summary[metric].max()) * 1.15)
            number_format = '.2f' if metric == 'Часов в неделю' else '.0f'
            comparisons = compare_by_course(chosen_summary, metric)
            st.caption('У каждого курса своя диаграмма и своя медиана. Шкала часов одинакова для всех курсов. '
                       'Цвет закреплён за группой и сохраняется при смене фильтров. '
                       'Минимальный объём — различие планов, а не фактическое отставание.')
            tables = []
            for course, ranked, median in comparisons:
                st.subheader(f'{course} · групп: {len(ranked)}')
                minimum = ranked[ranked['Минимум по выборке']]
                st.caption(f'Медиана выбранных групп этого курса: {median:g}. '
                           + ('У всех одинаковое значение.' if ranked[metric].nunique() == 1 else
                              'Минимум: ' + ', '.join(minimum['Группа']) + f' ({ranked[metric].min():g}).'))
                plotted = ranked.head(20)
                height = max(180, len(plotted) * 32)
                bars = alt.Chart(plotted).mark_bar().encode(
                    x=alt.X(f'{metric}:Q', title=metric, scale=alt.Scale(domain=[0, upper])),
                    y=alt.Y('Группа:N', sort=plotted['Группа'].tolist(), title=None),
                    color=alt.Color('Группа:N', scale=color_scale, legend=None),
                    tooltip=['Группа', 'Курс', metric, 'Медиана выбранных групп курса',
                             'Отклонение от медианы', 'Отклонение, %'])
                labels = bars.mark_text(align='left', dx=5, color='#e6e6e6').encode(
                    text=alt.Text(f'{metric}:Q', format=number_format), color=alt.value('#e6e6e6'))
                rule = alt.Chart(pd.DataFrame({'Медиана': [median]})).mark_rule(
                    color='#e6e6e6', strokeDash=[4, 4]).encode(x='Медиана:Q')
                chart_view((bars + labels + rule).properties(height=height),
                           f'{course}: сравнение групп по показателю {metric}; пунктир — медиана этого курса')
                if len(ranked) > 20:
                    st.caption('Показаны 20 групп с наименьшим значением; все группы включены в таблицу ниже.')
                with st.expander(f'{course} · структура часов и предметы'):
                    composition = ranked[['Группа', 'Лекции', 'Практики и семинары', 'Лабораторные']].melt(
                        id_vars='Группа', var_name='Вид занятий', value_name='Часы')
                    chart_view(alt.Chart(composition[composition['Группа'].isin(plotted['Группа'])]).mark_bar().encode(
                        y=alt.Y('Группа:N', sort=plotted['Группа'].tolist(), title=None),
                        x=alt.X('Часы:Q', stack='zero', title='Аудиторные часы'),
                        color=alt.Color('Группа:N', scale=color_scale, legend=None),
                        opacity=alt.Opacity('Вид занятий:N', scale=alt.Scale(
                            domain=['Лекции', 'Практики и семинары', 'Лабораторные'], range=[1, .7, .45]),
                            legend=alt.Legend(title='Вид занятий · насыщенность')),
                        order=alt.Order('Вид занятий:N'),
                        tooltip=['Группа', 'Вид занятий', 'Часы']
                    ).properties(height=height), f'{course}: структура часов; цвет — группа, насыщенность — вид занятий')
                    chart_view(alt.Chart(ranked).mark_circle(size=110, opacity=.9).encode(
                        x=alt.X('Предметов:Q', title='Количество предметов', axis=alt.Axis(tickMinStep=1), scale=alt.Scale(zero=True)),
                        y=alt.Y('Аудиторные часы:Q', title='Аудиторные часы за семестр', scale=alt.Scale(zero=True)),
                        color=alt.Color('Группа:N', scale=color_scale, legend=None),
                        tooltip=['Группа', 'Курс', 'Предметов', 'Аудиторные часы', 'Преподавателей']
                    ).properties(height=260).interactive(), f'{course}: часы и число предметов по группам')
                tables.append(ranked)
            combined = pd.concat(tables, ignore_index=True).drop(columns='Минимум по выборке')
            st.subheader('Все выбранные группы · сравнение внутри курса')
            st.dataframe(combined, hide_index=True, width='stretch')
            st.download_button('Скачать сравнение · CSV', combined.to_csv(index=False, sep=';').encode('utf-8-sig'),
                               file_name=f'comparison-semester-{semester_number}.csv', mime='text/csv')

    with subjects:
        st.subheader('Сравнение программ по предметам')
        chosen_for_subjects = st.session_state.get('stats_comparison_groups', [])
        chosen_for_subjects = [g for g in chosen_for_subjects if g in set(scoped['Группа'])]
        if not chosen_for_subjects:
            st.info('Выберите группы во вкладке «Сравнение групп», чтобы сопоставить их предметы.')
        else:
            st.caption('Группы: ' + ', '.join(chosen_for_subjects) if len(chosen_for_subjects) <= 8 else f'Сравниваем {len(chosen_for_subjects)} групп, выбранных во вкладке «Сравнение групп».')
            matrix = subject_matrix(scope_frame, chosen_for_subjects)
            limit = st.slider('Предметов на тепловой карте', 5, 40, 15, key='stats_subject_limit')
            if matrix.empty:
                st.info('У выбранных групп нет ненулевой нагрузки.')
            else:
                top = matrix.loc[matrix.sum(axis=1).sort_values(ascending=False).head(limit).index]
                if len(top.columns) > 16:
                    top = top.iloc[:, :16]
                    st.caption('На карте показаны первые 16 групп; полная выборка доступна в таблице ниже. Для точного сравнения выберите группы вручную.')
                heat = top.reset_index().melt(id_vars='Предмет', var_name='Группа', value_name='Часы')
                chart_view(alt.Chart(heat).mark_rect(stroke='#333333', strokeWidth=1).encode(
                    x=alt.X('Группа:N', sort=top.columns.tolist(), title=None, axis=alt.Axis(labelAngle=-30)),
                    y=alt.Y('Предмет:N', sort=top.index.tolist(), title=None,
                            axis=alt.Axis(labelLimit=280, labelExpr="length(datum.label) > 42 ? slice(datum.label, 0, 39) + '…' : datum.label")),
                    color=alt.Color('Часы:Q', scale=alt.Scale(range=['#242a29', ACCENT]), title='Аудиторные часы'),
                    tooltip=['Группа', 'Предмет', 'Часы']
                ).properties(height=max(180, len(top) * 30)), 'Тепловая карта аудиторных часов по предметам и группам')
                st.caption('Ноль на карте означает отсутствие аудиторных часов по этому предмету: предмет может '
                           'отсутствовать в плане или иметь только экзамен, зачёт либо другой вид нагрузки. '
                           'Полное название и точные часы доступны при наведении. Разные программы не обязаны совпадать.')
                st.dataframe(matrix, width='stretch')
        st.subheader('Подробно об одной группе')
        detail_group = st.selectbox('Группа для подробного просмотра', scoped['Группа'].tolist(), key='stats_detail_group')
        detail = scope_frame[scope_frame['Группа'] == detail_group]
        detail = detail.groupby('Предмет', as_index=False)[['Аудиторные часы', 'Прочие часы', 'Всего часов']].sum()
        detail = detail[detail['Всего часов'] > 0].sort_values('Всего часов', ascending=False)
        if detail.empty:
            st.info('В нагрузках этой группы все часы равны нулю.')
        else:
            chart_view(alt.Chart(detail.head(12)).mark_bar(color=ACCENT).encode(
                x=alt.X('Аудиторные часы:Q', title='Аудиторные часы'),
                y=alt.Y('Предмет:N', sort='-x', title=None, axis=alt.Axis(labelLimit=280)),
                tooltip=['Предмет', 'Аудиторные часы', 'Прочие часы', 'Всего часов']
            ).properties(height=max(140, min(len(detail), 12) * 28)), 'До 12 предметов группы с наибольшим общим объёмом нагрузки')
            st.dataframe(detail, hide_index=True, width='stretch')

    with st.expander('Все группы выбранных курсов · таблица и выгрузка'):
        st.dataframe(scoped, hide_index=True, width='stretch')
        st.download_button('Скачать статистику · CSV', scoped.to_csv(index=False, sep=';').encode('utf-8-sig'),
                           file_name=f'workload-{academic_year}-semester-{semester_number}.csv', mime='text/csv')
