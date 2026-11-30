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
    def test_08_priority_formula(self):
        self.add('2026-12-01','5','6'); self.add('2026-12-01','2','2'); self.assertEqual([t['score'] for t in self.result()['ranked']],[76,48])
if __name__=='__main__': unittest.main(verbosity=2)
