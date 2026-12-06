import sqlite3

with sqlite3.connect('courses_demo.db') as conn:
    conn.execute('''CREATE TABLE IF NOT EXISTS courses (
        id INTEGER PRIMARY KEY,
        name TEXT UNIQUE NOT NULL
    )''')
    name = input('請輸入課程名稱：').strip()
    if name:
        conn.execute('INSERT OR IGNORE INTO courses(name) VALUES (?)', (name,))
    for course in conn.execute('SELECT * FROM courses ORDER BY id'):
        print(course)
