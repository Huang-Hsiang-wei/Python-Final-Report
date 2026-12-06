import sqlite3
from datetime import date

# 獨立測試使用記憶體資料庫，不需要第一部分
conn = sqlite3.connect(':memory:')
conn.execute('''CREATE TABLE tasks (
    id INTEGER PRIMARY KEY, course TEXT NOT NULL,
    name TEXT NOT NULL, due TEXT NOT NULL,
    importance INTEGER, hours REAL,
    completed INTEGER DEFAULT 0
)''')

def show_tasks():
    for task in conn.execute('SELECT * FROM tasks ORDER BY id'):
        print(task)

# 新增
conn.execute('''INSERT INTO tasks(course, name, due, importance, hours)
    VALUES (?, ?, ?, ?, ?)''', ('Python', '期末報告', date.today().isoformat(), 5, 3))
conn.execute('''INSERT INTO tasks(course, name, due, importance, hours)
    VALUES (?, ?, ?, ?, ?)''', ('資訊檢索', '閱讀心得', date.today().isoformat(), 3, 2))
print('新增後：')
show_tasks()

# 修改、標記完成、刪除
conn.execute('UPDATE tasks SET hours = ? WHERE id = ?', (5, 1))
conn.execute('UPDATE tasks SET completed = ? WHERE id = ?', (1, 1))
conn.execute('DELETE FROM tasks WHERE id = ?', (2,))
conn.commit()
print('修改及刪除後：')
show_tasks()
conn.close()
