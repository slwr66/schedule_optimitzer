from streamlit.testing.v1 import AppTest


def controls():
    return AppTest.from_string('''
from schedule_ui import schedule_filters
schedule_filters(['G', 'H'], ['T', 'U'], 16, 'top')
schedule_filters(['G', 'H'], ['T', 'U'], 16, 'bottom')
''').run()


def test_filters_sync_in_both_directions():
    app = controls()
    app.selectbox(key='schedule_top_group').set_value('G').run()
    assert app.selectbox(key='schedule_bottom_group').value == 'G'
    app.selectbox(key='schedule_bottom_week').set_value(7).run()
    assert app.selectbox(key='schedule_top_week').value == 7
    app.selectbox(key='schedule_bottom_teacher').set_value('U').run()
    assert app.selectbox(key='schedule_top_teacher').value == 'U'
    assert not app.exception


def test_first_and_last_week_preserve_other_filters():
    app = controls()
    app.selectbox(key='schedule_top_group').set_value('H').run()
    app.button(key='schedule_bottom_last').click().run()
    assert app.selectbox(key='schedule_top_week').value == 16
    assert app.selectbox(key='schedule_bottom_week').value == 16
    assert app.selectbox(key='schedule_top_group').value == 'H'
    app.button(key='schedule_top_first').click().run()
    assert app.selectbox(key='schedule_bottom_week').value == 1
    assert not app.exception


def test_week_dates_preserve_schedule_week_mapping():
    app = controls()
    field = app.selectbox(key='schedule_top_week')
    assert field.label == 'Начало недели'
    assert field.options[0] == '31.08.2026'
    assert field.options[1] == '07.09.2026'
    assert field.options[-1] == '14.12.2026'
    field.set_value(2).run()
    assert app.selectbox(key='schedule_top_week').value == 2
    assert app.selectbox(key='schedule_bottom_week').value == 2
