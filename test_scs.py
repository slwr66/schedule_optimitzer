from collections import Counter
from copy import deepcopy
import pytest
import scs
from core import KINDS, solve_week


def workload(group, subject='Math', count=4):
    return dict(id='12345678'+group, Группа=group, Семестр='осень', Предмет=subject,
                Преподаватель='T', Источник=group, **{k: count if k == 'Лекц' else 0 for k in KINDS})


def stream(group, subject='Math', count=4):
    return dict(group=group, subject=subject, semester='осень', teacher='T', kind='Лекция', hours=str(count))


def test_joint_class_conserves_hours_and_uses_one_room():
    rows=[workload('G'),workload('H','Physics')]
    original=deepcopy(rows)
    weeks=scs.build_lessons(rows, [[stream('G'),stream('H','Physics')]], 2)
    assert rows==original
    assert [len(w) for w in weeks]==[1,1]
    result=solve_week(weeks[0], {}, days=1, periods=1, rooms=1)
    assert result['status']=='OPTIMAL'
    assert {(r['Группа'],r['Предмет']) for r in result['rows']}=={('G','Math'),('H','Physics')}
    totals=Counter()
    for week in weeks:
        for lesson in week:
            for member in lesson['Участники']:
                totals[member['Группа']]+=lesson['Часы']
    assert totals=={'G':4,'H':4}


def test_joint_class_blocks_each_group():
    joint=scs.build_lessons([workload('G'),workload('H')],[[stream('G'),stream('H')]],2)[0][0]
    other={**joint,'id':'other','Преподаватель':'U','Группа':'H'}
    other.pop('Участники')
    assert solve_week([joint,other],{},days=1,periods=1)['status']=='INFEASIBLE'


def test_inconsistent_stream_fails_without_mutating_input():
    rows=[workload('G'),workload('H')]
    original=deepcopy(rows)
    with pytest.raises(ValueError,match='неодинаковые часы'):
        scs.build_lessons(rows,[[stream('G'),stream('H',count=2)]],2)
    assert rows==original


def test_missing_stream_member_fails():
    with pytest.raises(ValueError,match='сопоставить нагрузку'):
        scs.build_lessons([workload('G')],[[stream('G'),stream('H')]],2)


def test_login_page_is_not_accepted_as_loads_or_streams():
    for parse in [scs.parse_loads,scs.parse_streams]:
        with pytest.raises(ValueError):
            parse('<html><form>Авторизация</form></html>')
