import sqlite3
from datetime import date
import math
import json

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
        columns = {r['name'] for r in self.conn.execute('PRAGMA table_info(tasks)')}
        with self.conn:
            for name, spec in [('kind', "TEXT NOT NULL DEFAULT 'assignment'"), ('start','TEXT'), ('recovery','TEXT'), ('remaining_hours','REAL'), ('cancelled','INTEGER NOT NULL DEFAULT 0'), ('resume_hours','REAL'), ('hard_deadline','INTEGER CHECK(hard_deadline IN (0,1))')]:
                if name not in columns:
                    self.conn.execute(f'ALTER TABLE tasks ADD COLUMN {name} {spec}')
                    if name == 'remaining_hours': self.conn.execute('UPDATE tasks SET remaining_hours=hours')
                    if name == 'resume_hours':
                        # Preserve any previously saved workload before making completed tasks consistently zero.
                        self.conn.execute('UPDATE tasks SET resume_hours=CASE WHEN remaining_hours>0 THEN remaining_hours ELSE NULL END, remaining_hours=0 WHERE completed=1')
                    if name == 'hard_deadline':
                        # Legacy exam/report distinctions are preserved when groups are merged.
                        from scheduler import LEGACY_EXAMS
                        placeholders=','.join('?' for _ in LEGACY_EXAMS)
                        self.conn.execute(f'UPDATE tasks SET hard_deadline=CASE WHEN kind IN ({placeholders}) THEN 1 ELSE 0 END',tuple(LEGACY_EXAMS))
            self.conn.execute('CREATE TABLE IF NOT EXISTS preferences(id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
    def preferences(self):
        from scheduler import DEFAULTS
        row=self.conn.execute('SELECT data FROM preferences WHERE id=1').fetchone()
        return {**DEFAULTS, **(json.loads(row[0]) if row else {})}
    def save_preferences(self, limit, rest, buffer, session):
        limit=float(limit) if str(limit).strip() else None
        if limit is not None and (not math.isfinite(limit) or not 0<=limit<=24): raise ValueError('工時上限須介於0至24')
        rest=sorted(set(int(x) for x in rest)); buffer=int(buffer); session=int(session)
        if any(x not in range(7) for x in rest) or buffer not in (0,1,2) or session not in (30,45,60,90): raise ValueError('偏好設定無效')
        with self.conn: self.conn.execute('INSERT OR REPLACE INTO preferences VALUES(1,?)',(json.dumps(dict(limit=limit,rest=rest,buffer=buffer,session=session)),))
    def _task(self, task_id):
        row=self.conn.execute('SELECT * FROM tasks WHERE id=?',(int(task_id),)).fetchone()
        if row is None: raise ValueError('找不到指定任務')
        return row

    @staticmethod
    def _flag(value):
        value=int(value)
        if value not in (0,1): raise ValueError('任務狀態無效')
        return value

    def progress(self, task_id, remaining):
        remaining=float(remaining)
        if not math.isfinite(remaining) or remaining<0: raise ValueError('剩餘工時須為非負有限數值')
        old=self._task(task_id)
        # The explicit "0 h" action is completion, not permanent loss of the prior estimate.
        resume=(old['resume_hours'] if old['completed'] else old['remaining_hours']) if remaining==0 else None
        with self.conn:
            self.conn.execute('UPDATE tasks SET remaining_hours=?, completed=?, resume_hours=? WHERE id=?',
                              (remaining,int(remaining==0),resume,int(task_id)))

    def cancel(self, task_id, value):
        self._task(task_id)
        with self.conn: self.conn.execute('UPDATE tasks SET cancelled=? WHERE id=?',(self._flag(value),int(task_id)))
    def _course(self, course_id):
        row=self.conn.execute('SELECT * FROM courses WHERE id=?',(int(course_id),)).fetchone()
        if row is None: raise ValueError('找不到指定課程')
        return row

    @staticmethod
    def _course_name(name):
        name=name.strip()
        if not name: raise ValueError('課程名稱不得空白')
        return name

    def add_course(self, name):
        name=self._course_name(name)
        try:
            with self.conn: self.conn.execute('INSERT INTO courses(name) VALUES(?)',(name,))
        except sqlite3.IntegrityError:
            raise ValueError('課程名稱已存在') from None

    def courses(self):
        return [dict(r) for r in self.conn.execute('SELECT * FROM courses ORDER BY id')]

    def rename_course(self, course_id, name):
        self._course(course_id)
        name=self._course_name(name)
        try:
            with self.conn:
                self.conn.execute('UPDATE courses SET name=? WHERE id=?',(name,int(course_id)))
        except sqlite3.IntegrityError:
            raise ValueError('課程名稱已存在') from None

    def delete_course(self, course_id, expected_name, expected_task_ids):
        """Delete a course and exactly the task set shown at confirmation, atomically."""
        course_id=int(course_id)
        ids=sorted(int(i) for i in expected_task_ids)
        with self.conn:
            self.conn.execute('BEGIN IMMEDIATE')
            course=self._course(course_id)
            actual=[row['id'] for row in self.conn.execute(
                'SELECT id FROM tasks WHERE course_id=? ORDER BY id',(course_id,))]
            if course['name']!=expected_name or actual!=ids:
                raise ValueError('課程名稱或任務清單已變更，請重新確認刪除')
            self.conn.execute('DELETE FROM tasks WHERE course_id=?',(course_id,))
            self.conn.execute('DELETE FROM courses WHERE id=?',(course_id,))

    def save_task(self, course_id, name, due, importance='', hours='', task_id=None, kind='assignment', start='', recovery='', hard_deadline=None):
        if not name.strip(): raise ValueError('任務名稱不得空白')
        due = date.fromisoformat(due).isoformat()
        importance = int(importance) if importance is not None and str(importance).strip() else None
        hours = float(hours) if hours is not None and str(hours).strip() else None
        if importance is not None and not 1 <= importance <= 5: raise ValueError('重要程度須為1至5')
        if hours is not None and (not math.isfinite(hours) or hours < 0): raise ValueError('工時須為非負有限數值')
        from scheduler import TYPES, LEGACY_TYPES, canonical_kind, is_hard_deadline
        raw_kind=kind
        kind=canonical_kind(kind)
        if kind not in TYPES: raise ValueError('任務類型無效')
        if kind=='major_exam':
            hard=1
        elif hard_deadline is None and raw_kind in LEGACY_TYPES:
            hard=int(is_hard_deadline({'kind':raw_kind}))
        elif hard_deadline is None or str(hard_deadline).strip()=='':
            raise ValueError('請選擇截止後是否允許補救')
        else:
            hard=self._flag(hard_deadline)
        self._course(course_id)
        start=date.fromisoformat(start).isoformat() if start else None
        recovery=date.fromisoformat(recovery).isoformat() if recovery else None
        if start and start>due: raise ValueError('開始日期不得晚於截止日期')
        if recovery and recovery<=due: raise ValueError('補救期限須晚於原截止日')
        if recovery and hard: raise ValueError('固定截止任務不適用補救期限，請留空')
        vals=(int(course_id),name.strip(),due,importance,hours,kind,start,recovery,hard)
        with self.conn:
            if task_id is None: self.conn.execute('INSERT INTO tasks(course_id,name,due,importance,hours,kind,start,recovery,hard_deadline,remaining_hours) VALUES(?,?,?,?,?,?,?,?,?,?)',(*vals,hours))
            else:
                old=self._task(task_id)
                previous=old['resume_hours'] if old['completed'] else old['remaining_hours']
                revised=hours if previous is None or old['hours'] is None else (None if hours is None else max(0,hours-max(0,old['hours']-previous)))
                if hours==old['hours']: revised=previous
                remaining,resume=(0,revised) if old['completed'] else (revised,None)
                self.conn.execute('UPDATE tasks SET course_id=?,name=?,due=?,importance=?,hours=?,kind=?,start=?,recovery=?,hard_deadline=?,remaining_hours=?,resume_hours=? WHERE id=?',(*vals,remaining,resume,int(task_id)))

    def tasks(self):
        return [dict(r) for r in self.conn.execute('SELECT tasks.*,courses.name AS course FROM tasks JOIN courses ON courses.id=tasks.course_id ORDER BY tasks.id')]

    def set_completed(self, task_id, completed):
        completed=self._flag(completed); old=self._task(task_id)
        if completed==old['completed']: return
        remaining,resume=(0,old['remaining_hours']) if completed else (old['resume_hours'],None)
        with self.conn:
            self.conn.execute('UPDATE tasks SET completed=?, remaining_hours=?, resume_hours=? WHERE id=?',
                              (completed,remaining,resume,int(task_id)))

    def delete(self, task_id):
        self._task(task_id)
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
