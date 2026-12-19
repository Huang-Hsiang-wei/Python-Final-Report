"""Boundary cases discovered during the Ver3.2 logic review."""
import random
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from database import Database
from scheduler import schedule, canonical_kind, TYPES, PREP_DAYS, is_hard_deadline

TODAY = date(2026, 12, 19)

def task(i, hours, days, kind='assignment', **overrides):
    return dict(id=i, name='同名任務', course=f'課程{i}', hours=hours,
                remaining_hours=hours, due=(TODAY+timedelta(days=days)).isoformat(),
                kind=kind, completed=0, **overrides)

class ScheduleLogicTests(unittest.TestCase):
    def runplan(self, tasks, **prefs):
        return schedule(tasks, {'buffer': 0, **prefs}, TODAY)

    def test_exams_never_scheduled_after_exam(self):
        for kind in ('quiz','midterm','final','course_exam','major_exam'):
            with self.subTest(kind=kind):
                r=self.runplan([task(1,8,0,kind)],limit=2)
                self.assertEqual([x['hours'] for x in r['weekly']],[2,0,0,0,0,0,0])
                self.assertAlmostEqual(r['remaining'][1],6)
                self.assertNotIn(1,r['finish'])
                self.assertTrue(any('課程1／同名任務：期限風險' in w for w in r['warnings']))

    def test_same_group_keeps_different_deadline_behavior(self):
        for kind in ('short_task','course_task'):
            with self.subTest(kind=kind):
                r=self.runplan([task(1,3,0,kind,hard_deadline=0),task(2,3,0,kind,hard_deadline=1)],limit=2)
                self.assertEqual(r['weekly'][0]['entries'][0]['id'],2)
                self.assertEqual(r['scheduled'][2],2)
                self.assertEqual(r['remaining'][2],1)
                self.assertNotIn(2,r['finish'])
                self.assertEqual(r['remaining'][1],0)
                self.assertTrue(all(item['id']!=2 for day in r['weekly'][1:] for item in day['entries']))
        major=self.runplan([task(1,8,0,'major_exam',hard_deadline=0)],limit=2)
        self.assertEqual(major['scheduled'][1],2)

    def test_future_assignment_late_work_marked_recovery(self):
        r=self.runplan([task(1,3,0)],limit=1)
        self.assertFalse(r['weekly'][0]['entries'][0]['overdue'])
        self.assertTrue(r['weekly'][1]['entries'][0]['overdue'])
        self.assertEqual(r['remaining'][1],0)
        self.assertTrue(any('期限風險' in w for w in r['warnings']))

    def test_auto_capacity_includes_recovery(self):
        r=self.runplan([task(1,14,-1),task(2,18,6)])
        self.assertEqual(r['capacity'],5)
        self.assertAlmostEqual(sum(r['scheduled'].values()),32)
        self.assertTrue(all(r['finish'][i]<=TODAY+timedelta(days=6) for i in (1,2)))
        self.assertFalse(any('未排入' in w for w in r['warnings']))

    def test_fixed_limit_prioritizes_current_deadlines(self):
        r=self.runplan([task(1,14,-1),task(2,21,6),task(3,30,40,'course_exam')],limit=3)
        self.assertEqual(r['finish'][2],TODAY+timedelta(days=6))
        self.assertTrue(all(d['hours']<=3 for d in r['weekly']))
        self.assertTrue(any('課程1／同名任務：無法在預設七天補救目標內完成' in w for w in r['warnings']))

    def test_joint_recovery_feasible_under_limit(self):
        r=self.runplan([task(1,14,-1),task(2,6,6)],limit=3)
        self.assertEqual(r['remaining'],{1:0,2:0})
        self.assertTrue(all(r['finish'][i]<=TODAY+timedelta(days=6) for i in (1,2)))

    def test_missed_explicit_recovery_warns(self):
        r=self.runplan([task(1,3,-5,recovery=(TODAY-timedelta(days=1)).isoformat())])
        self.assertTrue(any('指定的補救期限也已逾期' in w for w in r['warnings']))

    def test_categories_and_preparation_periods(self):
        self.assertEqual(set(TYPES),{'short_task','course_task','major_exam'})
        self.assertEqual(canonical_kind('midterm'),'course_task')
        self.assertEqual(canonical_kind('final'),'course_task')
        for kind, days in PREP_DAYS.items():
            with self.subTest(kind=kind):
                r=self.runplan([task(1,1,99,kind)])
                expected=TODAY if kind=='short_task' else TODAY+timedelta(days=100-days)
                self.assertEqual(r['jobs'][0]['start'],expected)
        long=self.runplan([task(1,120,99,'major_exam')])
        self.assertEqual(long['jobs'][0]['start'],TODAY+timedelta(days=20))
        explicit=self.runplan([task(1,2,99,'major_exam',start=(TODAY+timedelta(days=90)).isoformat())])
        self.assertEqual(explicit['first'][1],TODAY+timedelta(days=90))

    def test_finished_major_exam_and_distinct_course_warnings(self):
        r=self.runplan([task(1,3,-1,'major_exam'),task(2,None,3),task(3,None,3)])
        self.assertNotIn(1,r['scheduled'])
        self.assertTrue(any('課程1／同名任務：固定截止日期已過' in w for w in r['warnings']))
        self.assertTrue(any('課程2／同名任務、課程3／同名任務' in w for w in r['warnings']))

    def test_randomized_conservation_and_constraints(self):
        rng=random.Random(20261219)
        for case in range(150):
            tasks=[]
            for i in range(rng.randint(1,8)):
                days=rng.randint(-3,70)
                kind=rng.choice(list(TYPES))
                extra={'hard_deadline':rng.randint(0,1)}
                if days>=0 and rng.random()<0.25:
                    extra['start']=(TODAY+timedelta(days=rng.randint(0,days))).isoformat()
                tasks.append(task(i+1,rng.randint(1,60)/2,days,kind,**extra))
            rest=rng.sample(range(7),rng.randint(0,3))
            limit=rng.choice([None,0,1,2.5,4,7])
            with self.subTest(case=case):
                r=self.runplan(tasks,rest=rest,limit=limit,buffer=rng.randint(0,2))
                self.assertAlmostEqual(sum(r['scheduled'].values()),sum(x[2] for x in r['forecast']),places=7)
                for j in r['jobs']:
                    i=j['id']
                    self.assertAlmostEqual(r['scheduled'][i]+r['remaining'][i],j['h'],places=7)
                    if j['hard_deadline'] and i in r['finish']:
                        self.assertLessEqual(r['finish'][i],j['due_date'])
                    if not j['soft'] and i in r['first']:
                        self.assertGreaterEqual(r['first'][i],j['start'])
                for day in r['weekly']:
                    self.assertLessEqual(day['hours'],r['capacity']+1e-8)
                    if date.fromisoformat(day['date']).weekday() in rest:
                        self.assertEqual(day['hours'],0)
                    for entry in day['entries']:
                        j=next(j for j in r['jobs'] if j['id']==entry['id'])
                        if j['hard_deadline']:
                            self.assertLessEqual(date.fromisoformat(day['date']),j['due_date'])

class ProgressLogicTests(unittest.TestCase):
    def setUp(self):
        self.db=Database(':memory:')
        self.db.add_course('物理')
        self.db.save_task(1,'作業','2027-01-01',hours=5)
    def tearDown(self): self.db.conn.close()
    def row(self): return self.db.tasks()[0]

    def test_complete_and_restore_both_paths(self):
        self.db.progress(1,2)
        self.db.set_completed(1,1)
        self.assertEqual((self.row()['completed'],self.row()['remaining_hours']),(1,0))
        self.db.set_completed(1,1)
        self.db.set_completed(1,0)
        self.assertEqual((self.row()['completed'],self.row()['remaining_hours']),(0,2))
        self.db.progress(1,0)
        self.db.progress(1,0)
        self.db.set_completed(1,0)
        self.assertEqual((self.row()['completed'],self.row()['remaining_hours']),(0,2))

    def test_edit_completed_does_not_return_it_to_schedule(self):
        self.db.progress(1,2)
        self.db.set_completed(1,1)
        self.db.save_task(1,'新名稱','2027-01-02',hours=7,task_id=1)
        self.assertEqual((self.row()['completed'],self.row()['remaining_hours']),(1,0))
        self.db.set_completed(1,0)
        self.assertEqual(self.row()['remaining_hours'],4)

    def test_unknown_workload_restores_unknown(self):
        self.db.save_task(1,'未知作業','2027-01-01',hours='')
        self.db.set_completed(2,1)
        self.db.set_completed(2,0)
        self.assertIsNone(self.db.tasks()[1]['remaining_hours'])

    def test_nonexistent_ids_and_invalid_flags_are_rejected(self):
        for action in (lambda:self.db.progress(99,1),lambda:self.db.set_completed(99,1),
                       lambda:self.db.delete(99),lambda:self.db.cancel(99,1),
                       lambda:self.db.cancel(1,9)):
            with self.assertRaises(ValueError): action()
        self.assertEqual(len(self.db.tasks()),1)

    def test_legacy_kind_can_be_saved_but_exam_cannot_have_recovery(self):
        self.db.save_task(1,'期中考','2027-01-01',hours=5,kind='midterm')
        self.assertEqual(self.db.tasks()[1]['kind'],'course_task')
        self.assertEqual(self.db.tasks()[1]['hard_deadline'],1)
        with self.assertRaisesRegex(ValueError,'固定截止任務不適用補救期限'):
            self.db.save_task(1,'檢定','2027-03-01',hours=30,kind='major_exam',recovery='2027-03-02')

class MigrationTests(unittest.TestCase):
    def test_ver31_database_migration_and_legacy_kind(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'study.db'
            with sqlite3.connect(path) as c:
                c.executescript("""
                    CREATE TABLE courses(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
                    INSERT INTO courses VALUES(1,'物理');
                    CREATE TABLE tasks(id INTEGER PRIMARY KEY,course_id INTEGER NOT NULL REFERENCES courses(id),
                      name TEXT NOT NULL,due TEXT NOT NULL,importance INTEGER,hours REAL,completed INTEGER,
                      kind TEXT NOT NULL DEFAULT 'assignment',start TEXT,recovery TEXT,remaining_hours REAL,
                      cancelled INTEGER NOT NULL DEFAULT 0);
                    INSERT INTO tasks VALUES(1,1,'期末考','2027-01-01',3,12,1,'final',NULL,NULL,4,0);
                    INSERT INTO tasks VALUES(2,1,'期中考','2027-01-01',3,8,0,'midterm',NULL,NULL,8,0);
                    INSERT INTO tasks VALUES(3,1,'已完成作業','2027-01-01',3,8,1,'assignment',NULL,NULL,0,0);
                """)
            db=Database(path)
            try:
                rows=db.tasks()
                self.assertEqual(len(rows),3)
                self.assertEqual((rows[0]['remaining_hours'],rows[0]['resume_hours']),(0,4))
                self.assertEqual(rows[1]['remaining_hours'],8)
                self.assertEqual([r['hard_deadline'] for r in rows],[1,1,0])
                db.set_completed(1,0)
                self.assertEqual(db.tasks()[0]['remaining_hours'],4)
                db.set_completed(3,0)
                self.assertIsNone(db.tasks()[2]['remaining_hours'])
                self.assertEqual(schedule(db.tasks(),today=TODAY)['jobs'][0]['kind'],'course_task')
            finally: db.conn.close()
            # A second startup must not repeat migration or destroy restored estimates.
            db=Database(path)
            try: self.assertEqual(db.tasks()[0]['remaining_hours'],4)
            finally: db.conn.close()

if __name__=='__main__':
    unittest.main(verbosity=2)
