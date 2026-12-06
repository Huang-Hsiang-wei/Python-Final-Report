from datetime import date, timedelta
import math
import sqlite3

with sqlite3.connect('availability_demo.db') as conn:
    conn.execute('''CREATE TABLE IF NOT EXISTS availability (
        day TEXT PRIMARY KEY, hours REAL NOT NULL CHECK(hours BETWEEN 0 AND 24)
    )''')
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(7)]
    for day in days:
        while True:
            try:
                hours = float(input(f'{day} 可用小時數：'))
                if not math.isfinite(hours) or not 0 <= hours <= 24:
                    raise ValueError
                conn.execute('INSERT OR REPLACE INTO availability VALUES (?, ?)', (day, hours))
                break
            except ValueError:
                print('請輸入 0～24 之間的數字。')
    data = dict(conn.execute('SELECT day, hours FROM availability'))
    print(f'未來七天可用時間：{sum(data[d] for d in days):g} 小時')
