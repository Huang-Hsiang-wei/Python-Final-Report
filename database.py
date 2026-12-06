import sqlite3
from datetime import date
import math

class Database:
    def __init__(self, path='study.db'):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.conn.executescript('''
        CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id), name TEXT NOT NULL, due TEXT NOT NULL, importance INTEGER CHECK(importance BETWEEN 1 AND 5), hours REAL CHECK(hours>=0), completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)));
        CREATE TABLE IF NOT EXISTS availability(day TEXT PRIMARY KEY, hours REAL NOT NULL CHECK(hours BETWEEN 0 AND 24));
        ''')
    def add_course(self, name):
        if not name.strip(): raise ValueError('課程名稱不得空白')
        with self.conn: self.conn.execute('INSERT INTO courses(name) VALUES(?)',(name.strip(),))
    def courses(self):
        return [dict(r) for r in self.conn.execute('SELECT * FROM courses ORDER BY id')]
    def save_task(self, course_id, name, due, importance='', hours='', task_id=None):
        if not name.strip(): raise ValueError('任務名稱不得空白')
        due = date.fromisoformat(due).isoformat()
        importance = int(importance) if importance is not None and str(importance).strip() else None
        hours = float(hours) if hours is not None and str(hours).strip() else None
        if importance is not None and not 1 <= importance <= 5: raise ValueError('重要程度須為1至5')
        if hours is not None and (not math.isfinite(hours) or hours < 0): raise ValueError('工時須為非負有限數值')
        vals=(int(course_id),name.strip(),due,importance,hours)
        with self.conn:
            if task_id is None: self.conn.execute('INSERT INTO tasks(course_id,name,due,importance,hours) VALUES(?,?,?,?,?)',vals)
            else: self.conn.execute('UPDATE tasks SET course_id=?,name=?,due=?,importance=?,hours=? WHERE id=?',(*vals,int(task_id)))
    def tasks(self):
        return [dict(r) for r in self.conn.execute('SELECT tasks.*,courses.name AS course FROM tasks JOIN courses ON courses.id=tasks.course_id ORDER BY tasks.id')]
    def set_completed(self, task_id, completed):
        with self.conn: self.conn.execute('UPDATE tasks SET completed=? WHERE id=?',(int(completed),int(task_id)))
    def delete(self, task_id):
        with self.conn: self.conn.execute('DELETE FROM tasks WHERE id=?',(int(task_id),))
    def set_availability(self, day, hours):
        self.set_availability_batch({day: hours})

    def set_availability_batch(self, values):
        # 先驗證全部欄位，再以單一交易寫入，避免部分儲存。
        rows = []
        for day, hours in values.items():
            day = date.fromisoformat(day).isoformat()
            hours = float(hours)
            if not math.isfinite(hours) or not 0 <= hours <= 24:
                raise ValueError('每日可用時間須介於0至24小時')
            rows.append((day, hours))
        with self.conn:
            self.conn.executemany(
                'INSERT INTO availability VALUES(?,?) ON CONFLICT(day) DO UPDATE SET hours=excluded.hours',
                rows
            )

    def availability(self):
        return {r['day']:r['hours'] for r in self.conn.execute('SELECT * FROM availability')}
