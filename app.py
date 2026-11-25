from pathlib import Path
import hashlib
import hmac
import json
import os
import pandas as pd
import streamlit as st
from core import DAYS, KINDS, EXCLUDED, parse_files, lessons_for_weeks, solve_week
import storage
import scs
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.error import URLError

ROOT = Path(__file__).parent
st.set_page_config(page_title='Ритм · Расписание', page_icon=':material/calendar_month:', layout='wide')
st.html('<style>' + (ROOT / 'ui.css').read_text() + '</style>')
st.html('<header class="rh-header"><div><h1>Ритм · расписание занятий</h1>'
        '<p>Нагрузки, пожелания преподавателей и планирование семестра</p></div>'
        '<span class="rh-meta">СарФТИ / учебное планирование</span></header>')
page = st.radio('Раздел', ['Нагрузки', 'Пожелания преподавателей', 'Оптимизация', 'Расписание'],
                horizontal=True, label_visibility='collapsed', key='page_navigation')

with st.sidebar:
    st.html('<div class="rh-brand"><strong>Параметры семестра</strong><p>Ритм · СарФТИ</p></div>')
    source = st.radio('Источник нагрузки', ['СарФТИ · SCS', 'CSV-файлы'])
    refresh = st.button('Обновить с сайта СарФТИ', disabled=source != 'СарФТИ · SCS')
    uploads = st.file_uploader('Загрузить CSV', type='csv', accept_multiple_files=True) if source == 'CSV-файлы' else []

streams = []
snapshot_path = ROOT / 'state' / 'scs_snapshot.json'
try:
    if source == 'СарФТИ · SCS':
        snapshot = json.loads(snapshot_path.read_text()) if snapshot_path.exists() else None
        if refresh or snapshot is None:
            try:
                with st.spinner('Получаем нагрузки и объединённые потоки всех групп СарФТИ…'):
                    updated = scs.fetch_snapshot()
                    scs.snapshot_rows(updated)
                    snapshot_path.parent.mkdir(exist_ok=True)
                    temporary = snapshot_path.with_suffix('.tmp')
                    temporary.write_text(json.dumps(updated, ensure_ascii=False))
                    temporary.replace(snapshot_path)
                    snapshot = updated
            except (URLError, OSError, ValueError) as exc:
                if snapshot is None:
                    raise ValueError(f'Не удалось загрузить данные СарФТИ: {exc}. Повторите обновление или выберите CSV-файлы.') from exc
                st.warning(f'Сайт недоступен или вернул некорректные данные. Используется сохранённая копия. {exc}')
        rows, warnings = scs.snapshot_rows(snapshot)
        streams = snapshot['streams']
        updated_at = datetime.fromisoformat(snapshot['fetched_at']).astimezone(ZoneInfo('Europe/Moscow')).strftime('%d.%m.%Y %H:%M МСК')
        st.sidebar.caption(f'Сохранённая копия SCS: {updated_at}. Все группы, оба семестра. Для свежих данных нажмите «Обновить».')
        st.sidebar.markdown('[Открыть источник СарФТИ](http://scs.sarfti.ru/load/printT)')
    else:
        files = [(f.name, f.getvalue()) for f in uploads] if uploads else [(p.name,p.read_bytes()) for p in sorted((ROOT/'data').glob('*.csv'))]
        if not files:
            st.info('Загрузите CSV в боковой панели или выберите источник «СарФТИ · SCS».')
            st.stop()
        rows, warnings = parse_files(files)
except (ValueError, UnicodeError, OSError) as exc:
    st.error(str(exc)); st.stop()
with st.sidebar:
    semesters = sorted({r['Семестр'] for r in rows})
    semester = st.selectbox('Семестр', semesters, index=semesters.index('осень') if 'осень' in semesters else 0)
    weeks = st.number_input('Учебных недель', 1, 30, 16)
    days = st.slider('Дней в неделе', 1, 6, 6)
    periods = st.slider('Пар в день', 1, 8, 6)
    hours = st.selectbox('Академических часов в паре', [2,1])
    st.caption('Дни считаются с понедельника. Время звонков задаётся учебным заведением.')

selected = [r for r in rows if r['Семестр'] == semester]
teachers = sorted({r['Преподаватель'] for r in selected})
prefs = storage.load(semester)
# Optional authentication: administrators set a password and teacher-token mapping.
admin_password = os.environ.get('SCHEDULE_ADMIN_PASSWORD', '')
role = 'Администратор'
identity = None
if admin_password:
    with st.sidebar:
        role = st.radio('Вход', ['Преподаватель','Администратор'])
        secret = st.text_input('Персональный ключ' if role == 'Преподаватель' else 'Пароль администратора', type='password')
    if role == 'Администратор':
        if not hmac.compare_digest(secret.encode(), admin_password.encode()):
            st.info('Введите пароль администратора.'); st.stop()
    else:
        token_path = ROOT/'state'/'teacher_tokens.json'
        tokens = json.loads(token_path.read_text()) if token_path.exists() else {}
        identity = next((t for t, token in tokens.items() if secret and hmac.compare_digest(secret.encode(),token.encode())), None)
        if identity is None:
            st.info('Введите персональный ключ, полученный у администратора.'); st.stop()
        if identity not in teachers:
            st.info('Для вас нет нагрузки в выбранном семестре.'); st.stop()
        page = 'Пожелания преподавателей'
else:
    st.sidebar.caption('Локальный режим · без пароля')

fingerprint = hashlib.sha256(json.dumps(["joint-model-v3",selected,streams,prefs,weeks,days,periods,hours],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
planning_error = None
try:
    lesson_weeks = scs.build_lessons(selected, streams, weeks, hours) if streams else lessons_for_weeks(selected, weeks, hours)
except ValueError as exc:
    planning_error = str(exc)
    lesson_weeks = []
if page != 'Пожелания преподавателей':
    a,b,c,d = st.columns(4)
    a.metric('Групп',len({r['Группа'] for r in selected}))
    b.metric('Преподавателей',len(teachers))
    c.metric('Аудиторных часов',f"{sum(r[k] for r in selected for k in KINDS):,}".replace(',', ' '))
    d.metric('Пожелания заполнены',f'{sum(t in prefs for t in teachers)} / {len(teachers)}')

if page == 'Нагрузки':
    st.subheader('Исходные нагрузки')
    st.info('Это часы за семестр. Учитываются лекции, практики, семинары и лабораторные. Зачёты, экзамены, консультации и другие виды показаны отдельно и не включаются в расписание пар.')
    group = st.selectbox('Группа', ['Все']+sorted({r['Группа'] for r in selected}))
    table = pd.DataFrame([r for r in selected if group == 'Все' or r['Группа'] == group])
    st.dataframe(table.drop(columns=['id']), hide_index=True, width="stretch")
    st.caption('Нулевая нагрузка не создаёт занятия. Для SCS объединённые занятия берутся из списка потоков сайта; для CSV потоки не заданы.')
    with st.expander('Нагрузка вне расчёта пар'):
        st.dataframe(pd.DataFrame([{'Вид':k,'Часы':sum(r[k] for r in selected)} for k in EXCLUDED]),hide_index=True)
    if warnings:
        with st.expander(f'Предупреждения импорта ({len(warnings)})'):
            for warning in warnings: st.write(warning)

elif page == 'Пожелания преподавателей':
    st.subheader('Когда удобно проводить занятия?')
    teacher = identity or st.selectbox('Преподаватель', teachers)
    existing = prefs.get(teacher,{})
    options = ['Нельзя', 'Нежелательно', 'Можно', 'Удобно']
    colors = {'Нельзя':'#df9292', 'Нежелательно':'#c9ad78', 'Можно':'#a5a5a5', 'Удобно':'#91b9a0'}
    value = dict(existing)
    st.caption('Нельзя · Нежелательно · Можно · Удобно. Выберите время и сохраните пожелания.')
    st.markdown("""<style>
    .st-key-preference_grid {overflow-x:auto;padding:4px 2px 8px}
    .st-key-preference_grid > div {min-width:720px}
    .st-key-preference_grid [data-testid='stHorizontalBlock'] {flex-wrap:nowrap!important;gap:12px!important}
    .st-key-preference_grid [data-testid='stColumn'] {min-width:105px!important;flex:1 1 0!important}
    .st-key-preference_grid [data-testid='stVerticalBlock'] {gap:4px!important}
    .st-key-preference_grid [data-testid='stSliderTickBar'],
    .st-key-preference_grid [data-testid='stSliderThumbValue'] {display:none!important}
    .st-key-preference_grid [data-testid='stSlider'] {padding:0 8px;min-height:26px}
    .st-key-preference_grid [data-testid='stMarkdownContainer'] p {font-size:12px;margin-bottom:0}
    </style>""", unsafe_allow_html=True)
    with st.container(key='preference_grid'):
        columns = st.columns(days)
        for day in range(days):
            with columns[day]:
                st.markdown(f'**{DAYS[day]}**')
                for period in range(periods):
                    key = 'pref_' + hashlib.sha256(f'{semester}:{teacher}:{day}:{period}'.encode()).hexdigest()[:16]
                    current = st.session_state.get(key, existing.get(f'{day}:{period}', 'Можно'))
                    with st.container(key=key + '_card'):
                        st.markdown(f"<div style='font-size:11px;border-top:1px solid #3a3a3a;padding-top:7px;color:{colors[current]}'>{period+1}-я · {current}</div>", unsafe_allow_html=True)
                        status = st.select_slider(f'{DAYS[day]}, {period+1}-я пара', options=options,
                            value=existing.get(f'{day}:{period}', 'Можно'), key=key, label_visibility='collapsed')
                        value[f'{day}:{period}'] = status
                        color = colors[status]
                        fill = options.index(status) / 3 * 100
                        st.markdown(f"<style>.st-key-{key}_card [data-rac]:has(> div > div > input[type='range']) > div:first-child {{background:linear-gradient(to right,{color} {fill}%,#444444 {fill}%)!important;height:6px;border-radius:999px}} .st-key-{key}_card [data-rac]:has(> div > input[type='range']) {{background:#f5f7fa!important;border:2px solid {color};width:14px;height:14px;box-shadow:none}} .st-key-{key}_card [data-baseweb='slider'] div[role='slider'] {{background:{color}!important;width:14px;height:14px}}</style>", unsafe_allow_html=True)
    if st.button('Сохранить пожелания', type='primary'):
        storage.save(teacher,semester,value)
        st.success('Пожелания сохранены в общей базе. При следующем расчёте они будут учтены.')
    with st.expander('Нагрузка преподавателя'):
        st.dataframe(pd.DataFrame([r for r in selected if r['Преподаватель']==teacher])[['Группа','Предмет']+KINDS],hide_index=True,width="stretch")

elif page == 'Оптимизация':
    st.subheader('Составить расписание')
    st.write('Обязательные условия: преподаватель и каждая подгруппа не могут находиться на двух занятиях одновременно. Запрещённое время не используется. Полная группа занимает обе подгруппы.')
    st.info('Занятия заранее равномерно распределяются по учебным неделям, затем оптимизируется время внутри каждой недели. Это ограничивает поиск: при неудаче попробуйте изменить число недель или ограничения. Глобальный оптимум всего семестра не гарантируется.')
    col1,col2,col3 = st.columns(3)
    max_daily = col1.number_input('Максимум пар у группы за день',1,8,min(5,periods))
    rooms = col2.number_input('Доступных аудиторий (0 — не учитывать)',0,100,0)
    seconds = col3.number_input('Лимит поиска на неделю, секунд',1,60,20 if streams else 5)
    st.markdown('#### Штрафы за окна и поздние пары')
    c1,c2,c3 = st.columns(3)
    group_gap_weight = c1.number_input('За слот окна у подгруппы', 0, 2000, 100, step=25)
    teacher_gap_weight = c2.number_input('За слот окна у преподавателя', 0, 2000, 100, step=25)
    late_weight = c3.number_input('За каждую пару после 4-й', 0, 2000, 150, step=25)
    st.caption('Окно — пустой слот между первым и последним занятием дня. Начало и конец дня не штрафуются. Окна считаются отдельно для каждой из двух подгрупп и для преподавателя. Поздние пары: 5-я ×1, 6-я ×2, 7-я ×3, 8-я ×4. Ноль отключает соответствующий штраф.')
    st.caption('Аудитории считаются взаимозаменяемыми: типы, вместимость и корпуса не заданы. Укороченное занятие занимает целый слот, но сохраняет фактическое число часов.')
    if not all(t in prefs for t in teachers):
        st.warning('Не все преподаватели заполнили пожелания. Для них любое время считается допустимым.')
    st.caption('Рассчитываются совместно все группы выбранного семестра. Потоки SCS занимают один слот преподавателя и аудитории для всех групп участников.')
    if planning_error:
        st.error(planning_error)
    if st.button('Оптимизировать расписание',type='primary', disabled=planning_error is not None):
        all_rows, statuses, failed = [], [], []
        bar = st.progress(0, text='Подготовка модели…')
        for w, lessons in enumerate(lesson_weeks):
            result = solve_week(lessons,prefs,days,periods,max_daily,rooms,seconds,group_gap_weight,teacher_gap_weight,late_weight)
            statuses.append({'Неделя':w+1, 'Статус':result['status'], 'Штраф':result.get('objective'), 'Нижняя граница':result.get('bound'), 'Окна подгрупп':result.get('group_gaps'), 'Окна преподавателей':result.get('teacher_gaps'), 'Поздние пары':result.get('late_lessons')})
            all_rows += [{**r,'Неделя':w+1} for r in result['rows']]
            if result.get('error'): failed.append(f'Неделя {w+1}: {result["error"]}')
            bar.progress((w+1)/weeks,text=f'Рассчитано недель: {w+1}/{weeks}')
        st.session_state['result'] = {'rows':all_rows,'statuses':statuses,'failed':failed,'fingerprint':fingerprint,'semester':semester,'settings':{'max_daily':max_daily,'rooms':rooms,'seconds':seconds,'group_gap_weight':group_gap_weight,'teacher_gap_weight':teacher_gap_weight,'late_weight':late_weight}}
        if failed:
            st.error('Полное расписание не построено. Увеличьте доступное время, дневной лимит или лимит поиска. Частичный результат не выдаётся как готовое расписание.')
            for failure in failed: st.write(failure)
        else: st.success('Расписание готово. Откройте раздел «Расписание».')
        st.dataframe(pd.DataFrame(statuses),hide_index=True)

elif page == 'Расписание':
    st.subheader('Расписание семестра')
    result = st.session_state.get('result')
    if not result:
        st.info('Сначала выполните расчёт в разделе «Оптимизация».'); st.stop()
    if result['fingerprint'] != fingerprint:
        st.warning('Нагрузки, параметры или пожелания изменились. Пересчитайте расписание перед использованием.'); st.stop()
    if result['failed']:
        st.error('Расчёт неполный. Исправьте ограничения и запустите оптимизацию снова.')
        st.write(result['failed']); st.stop()
    df = pd.DataFrame(result['rows'])
    if df.empty:
        st.info('В этом семестре нет аудиторных занятий.'); st.stop()
    st.caption(f'Семестр: {result["semester"]}. Параметры расчёта: {result["settings"]}. OPTIMAL — доказан оптимум недели; FEASIBLE — найден допустимый вариант.')
    st.metric('Занятий в удобное время', f'{(df["Предпочтение"] == "Удобно").mean():.0%}')
    x,y,z = st.columns(3)
    week = x.selectbox('Учебная неделя', range(1,weeks+1))
    group = y.selectbox('Фильтр группы',['Все']+sorted(df['Группа'].unique()))
    teacher = z.selectbox('Фильтр преподавателя',['Все']+sorted(df['Преподаватель'].unique()))
    view = df[df['Неделя']==week]
    if group != 'Все': view = view[view['Группа']==group]
    if teacher != 'Все': view = view[view['Преподаватель']==teacher]
    calendar = []
    for p in range(1,periods+1):
        row = {'Пара':p}
        for day in DAYS[:days]:
            slots = view[(view['День']==day)&(view['Пара']==p)]
            row[day] = '\n\n'.join(f'{r["Группа"]} · {r["Предмет"]} ({r["Вид"]}) · {r["Преподаватель"]}' for r in slots.to_dict('records')) or '—'
        calendar.append(row)
    st.dataframe(pd.DataFrame(calendar),hide_index=True,width="stretch",row_height=100)
    columns = ['Неделя','День','Пара','Группа','Подгруппа','Предмет','Вид','Преподаватель','Часы','Предпочтение','Источник']
    st.dataframe(view[columns],hide_index=True,width="stretch")
    st.download_button('Скачать весь семестр · CSV',df[columns].to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='schedule.csv',mime='text/csv')
    with st.expander('Качество решения по неделям'): st.dataframe(pd.DataFrame(result['statuses']),hide_index=True)
