from pathlib import Path
from collections import Counter
import pytest
from core import *

def lesson(id='a',teacher='T',group='G',subgroup=0):
    return {'id':id,'Преподаватель':teacher,'Группа':group,'Подгруппа':subgroup,'Предмет':'S','Вид':'Лекц','Часы':2}

def test_preference_and_forbidden():
    r=solve_week([lesson()],{'T':{'0:0':'Нельзя','0:1':'Можно','0:2':'Удобно'}},days=1,periods=3)
    assert r['rows'][0]['Пара']==3

def test_impossible():
    assert solve_week([lesson()],{'T':{'0:0':'Нельзя'}},days=1,periods=1)['status']=='INFEASIBLE'

def test_teacher_conflict():
    r=solve_week([lesson(),lesson('b',group='H')],{},days=1,periods=1)
    assert r['status']=='INFEASIBLE'

def test_subgroups_and_whole_group():
    ls=[lesson(subgroup=1),lesson('b',teacher='U',subgroup=2)]
    assert len(solve_week(ls,{},days=1,periods=1)['rows'])==2
    ls.append(lesson('c',teacher='V'))
    assert solve_week(ls,{},days=1,periods=1)['status']=='INFEASIBLE'

def test_rooms_and_daily_limit():
    ls=[lesson(),lesson('b',teacher='U',group='H')]
    assert solve_week(ls,{},days=1,periods=1,rooms=1)['status']=='INFEASIBLE'
    assert solve_week([lesson(),lesson('b')],{},days=1,periods=2,max_daily=1)['status']=='INFEASIBLE'

def test_real_import_hours():
    rows,warnings=parse_files([(p.name,p.read_bytes()) for p in (Path(__file__).parent/'data').glob('*.csv')])
    assert len(rows)==565
    for semester in {r['Семестр'] for r in rows}:
        selected=[r for r in rows if r['Семестр']==semester]
        lessons=sum(lessons_for_weeks(selected,16),[])
        actual=Counter()
        expected=Counter()
        for r in selected:
            for k in KINDS:expected[r['Источник'],k]+=r[k]
        for l in lessons:actual[l['Источник'],l['Вид']]+=l['Часы']
        assert actual==expected

def test_bad_csv():
    with pytest.raises(ValueError):parse_files([('bad.csv',b'a;b\n1;2')])

def test_storage(tmp_path,monkeypatch):
    import storage
    monkeypatch.setattr(storage,'DB',tmp_path/'preferences.db')
    storage.save('T','осень',{'0:0':'Нельзя'})
    storage.save('U','осень',{'0:0':'Удобно'})
    assert storage.load('весна')=={}
    assert len(storage.load('осень'))==2

def test_gap_penalty_changes_choice():
    ls=[lesson(),lesson('b')]
    pref={'T':{'0:0':'Удобно','0:1':'Можно','0:2':'Удобно'}}
    baseline=solve_week(ls,pref,days=1,periods=3,group_gap_weight=0,teacher_gap_weight=0)
    optimized=solve_week(ls,pref,days=1,periods=3,group_gap_weight=100,teacher_gap_weight=100)
    assert baseline['teacher_gaps']==1 and baseline['group_gaps']==2
    assert optimized['teacher_gaps']==0 and optimized['group_gaps']==0
    assert sorted(r['Пара'] for r in optimized['rows'])==[1,2]

def test_late_threshold_and_penalty():
    pref={'T':{f'0:{p}':'Нельзя' for p in range(3)}}
    pref['T'].update({'0:3':'Можно','0:4':'Удобно'})
    baseline=solve_week([lesson()],pref,days=1,periods=5,late_weight=0)
    optimized=solve_week([lesson()],pref,days=1,periods=5,late_weight=150)
    assert baseline['rows'][0]['Пара']==5
    assert optimized['rows'][0]['Пара']==4
    assert optimized['late_lessons']==0

def test_gap_counts_empty_slots_not_breaks():
    pref={'T':{'0:0':'Удобно','0:1':'Нельзя','0:2':'Нельзя','0:3':'Удобно'}}
    r=solve_week([lesson(),lesson('b')],pref,days=1,periods=4)
    assert r['teacher_gaps']==2 and r['group_gaps']==4
