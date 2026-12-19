"""Data-level tests of course management, merged task categories and migration."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from database import Database
from scheduler import is_hard_deadline, canonical_kind

class CourseManagementTests(unittest.TestCase):
    def setUp(self):
        self.db=Database(':memory:')
        self.db.add_course('課程 A')
        self.db.add_course('課程 B')
        self.db.save_task(1,'A小考','2027-01-01',hours=6,kind='short_task',hard_deadline=1)
        self.db.save_task(1,'A報告','2027-01-02',hours=9,kind='course_task',hard_deadline=0)
        self.db.save_task(2,'B作業','2027-01-03',hours=3)
        self.db.progress(1,2)
        self.db.set_completed(2,1)
    def tearDown(self):
        self.db.conn.close()
    def test_rename_preserves_related_tasks_and_state(self):
        before=self.db.tasks()
        self.db.rename_course(1,'新課程 A')
        after=self.db.tasks()
        self.assertEqual([x['course'] for x in after],['新課程 A','新課程 A','課程 B'])
        self.assertEqual([{k:v for k,v in x.items() if k!='course'} for x in before],
                         [{k:v for k,v in x.items() if k!='course'} for x in after])
    def test_blank_duplicate_and_missing_course_rename(self):
        for cid,name in [(1,' '),(1,'課程 B'),(99,'新課程')]:
            with self.subTest(cid=cid,name=name):
                with self.assertRaises(ValueError):
                    self.db.rename_course(cid,name)
        self.assertEqual([x['name'] for x in self.db.courses()],['課程 A','課程 B'])
    def test_delete_removes_only_course_and_all_attached_tasks(self):
        self.db.delete_course(1,'課程 A',[1,2])
        self.assertEqual([x['course'] for x in self.db.tasks()],['課程 B'])
        self.assertEqual([x['id'] for x in self.db.courses()],[2])
    def test_delete_rejects_wrong_name_or_task_snapshot(self):
        for name,ids in [('課程 B',[1,2]),('課程 A',[1]),('課程 A',[1,2,3])]:
            with self.subTest(name=name,ids=ids):
                with self.assertRaisesRegex(ValueError,'請重新確認'):
                    self.db.delete_course(1,name,ids)
        self.assertEqual(len(self.db.tasks()),3)
        self.assertEqual(len(self.db.courses()),2)
    def test_failed_course_delete_rolls_back_task_deletion(self):
        self.db.conn.executescript("""
           CREATE TRIGGER prevent_course_deletion BEFORE DELETE ON courses
           BEGIN SELECT RAISE(ABORT,'intentional test failure'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.delete_course(1,'課程 A',[1,2])
        self.assertEqual(len(self.db.tasks()),3)
        self.assertEqual(len(self.db.courses()),2)

class CategoryMigrationTests(unittest.TestCase):
    def test_ver32_data_preserves_deadline_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'study.db'
            with sqlite3.connect(path) as c:
                c.executescript("""
                    CREATE TABLE courses(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
                    INSERT INTO courses VALUES(1,'物理');
                    CREATE TABLE tasks(id INTEGER PRIMARY KEY,course_id INTEGER NOT NULL REFERENCES courses(id),
                      name TEXT NOT NULL,due TEXT NOT NULL,importance INTEGER,hours REAL,completed INTEGER,
                      kind TEXT NOT NULL DEFAULT 'assignment',start TEXT,recovery TEXT,remaining_hours REAL,
                      cancelled INTEGER NOT NULL DEFAULT 0,resume_hours REAL);
                """)
                kinds=['assignment','quiz','course_exam','project','major_exam','midterm','final']
                for i,k in enumerate(kinds,1):
                    c.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                              (i,1,k,'2027-05-01',3,10,0,k,None,None,6,0,None))
            db=Database(path)
            try:
                rows=db.tasks()
                self.assertEqual([canonical_kind(t['kind']) for t in rows],
                                 ['short_task','short_task','course_task','course_task','major_exam','course_task','course_task'])
                self.assertEqual([is_hard_deadline(t) for t in rows],
                                 [False,True,True,False,True,True,True])
                self.assertEqual([t['remaining_hours'] for t in rows],[6]*7)
                db.save_task(1,'作業（改名）','2027-05-01',hours=10,task_id=1,kind='short_task',hard_deadline=0)
                self.assertEqual(db.tasks()[0]['kind'],'short_task')
                self.assertEqual(db.tasks()[0]['remaining_hours'],6)
            finally:
                db.conn.close()
            db=Database(path)
            try:
                self.assertFalse(is_hard_deadline(db.tasks()[0]))
                self.assertTrue(is_hard_deadline(db.tasks()[1]))
            finally:
                db.conn.close()

if __name__=='__main__':
    unittest.main(verbosity=2)
