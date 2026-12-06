import unittest,tempfile
from pathlib import Path
from datetime import date
from database import Database
from analysis import analyze
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'test.db'; self.db=Database(self.path); self.db.add_course('Python'); self.today=date(2026,11,30)
    def tearDown(self): self.db.conn.close(); self.tmp.cleanup()
    def add(self,due='2026-12-01',importance='4',hours='3'): self.db.save_task(1,'報告',due,importance,hours)
    def result(self): return analyze(self.db.tasks(),self.db.availability(),self.today)
    def test_01_create_persistence(self):
        self.add(); other=Database(self.path); self.assertEqual(other.tasks()[0]['name'],'報告'); other.conn.close()
    def test_02_edit_delete(self):
        self.add(); self.db.save_task(1,'期末','2026-12-02','5','6',1); self.assertEqual(self.db.tasks()[0]['hours'],6); self.db.delete(1); self.assertEqual(self.db.tasks(),[])
    def test_03_window_and_capacity(self):
        self.add('2026-12-06',hours='4'); self.add('2026-12-07',hours='9'); self.db.set_availability('2026-11-30',2); r=self.result(); self.assertEqual((r['total'],r['gap'],r['missing_days']),(4,-2,6))
    def test_04_priority_overdue(self):
        self.add('2026-11-29','1','1'); self.add('2026-11-30','5','9'); self.assertEqual(self.result()['ranked'][0]['remaining'],-1)
    def test_05_optional_and_completed(self):
        self.add(importance='',hours=''); self.assertEqual(self.result()['missing_hours'],1); self.db.set_completed(1,1); self.assertEqual(self.result()['ranked'],[])
    def test_06_invalid_date_hours(self):
        for due,h in [('2026-02-30','2'),('2026-12-01','-1')]:
            with self.assertRaises(ValueError): self.add(due,hours=h)
        self.assertEqual(self.db.tasks(),[])
    def test_07_invalid_capacity(self):
        with self.assertRaises(ValueError): self.db.set_availability('2026-11-30',25)
    def test_08_priority_rules(self):
        # 期限優先；同日重要程度優先；同重要程度比較工時；缺值與 ID。
        for due, imp, hours in [
            ('2026-12-02','5','20'), ('2026-12-01','2','10'),
            ('2026-12-01','5','2'), ('2026-12-01','5','6'),
            ('2026-12-01','','0'), ('2026-12-01','3',''),
            ('2026-12-01','5','6'), ('2026-11-29','1','1'),
        ]: self.add(due,imp,hours)
        self.assertEqual([t['id'] for t in self.result()['ranked']], [8,4,7,3,5,6,2,1])
        self.db.set_completed(4,1)
        self.assertEqual([t['id'] for t in self.result()['ranked']], [8,7,3,5,6,2,1])
    def test_09_missing_hours_and_stable_order(self):
        self.add('2026-12-01', '', '')
        self.add('2026-12-01', '3', '0')
        self.add('2026-12-01', '3', '0')
        r = self.result()
        self.assertEqual([t['id'] for t in r['ranked']], [2, 3, 1])
        self.assertEqual(r['missing_hours'], 1)
        self.assertEqual(r['total'], 0)
        self.assertEqual(r['missing_days'], 7)
    def test_10_daily_totals_and_year_boundary(self):
        self.today = date(2026, 12, 29)
        for due, hours in [('2026-12-28','9'),('2026-12-29','1.5'),('2027-01-01','2.5'),('2027-01-01','3'),('2027-01-05','10')]:
            self.add(due, hours=hours)
        self.db.set_completed(3, 1)
        self.db.set_availability('2027-01-01', 2.5)
        r = self.result()
        self.assertEqual(r['days'][-1], '2027-01-04')
        self.assertEqual(r['total'], 4.5)
        self.assertEqual(r['daily'][3]['demand'], 3)
        self.assertEqual(r['gap'], -2)
        self.assertEqual(r['overdue'], 1)
    def test_11_batch_atomicity(self):
        self.db.set_availability('2026-11-30', 2)
        with self.assertRaises(ValueError):
            self.db.set_availability_batch({'2026-11-30': 5, '2026-12-01': 25})
        self.assertEqual(self.db.availability(), {'2026-11-30': 2})
if __name__=='__main__': unittest.main(verbosity=2)
