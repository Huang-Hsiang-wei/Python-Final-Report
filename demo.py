"""建立獨立的展示資料庫 demo.db，不會修改正式 study.db。"""
from datetime import date, timedelta
from pathlib import Path
from database import Database

path = Path('demo.db')
if path.exists():
    raise SystemExit('demo.db 已存在，為避免覆寫資料，程式停止。')
db = Database(path)
today = date.today()
for name in ['Python', '資訊檢索', '圖書館管理']:
    db.add_course(name)
for course, name, offset, importance, hours in [
    (1, '期末專題', 2, 5, 8),
    (2, '期末考準備', 4, 5, 9),
    (3, '閱讀心得', 6, 3, 4),
    (1, '練習作業', -1, 2, 1),
]:
    db.save_task(course, name, (today+timedelta(days=offset)).isoformat(), importance, hours)
for i in range(7):
    db.set_availability((today+timedelta(days=i)).isoformat(), 2)
db.conn.close()
print('展示資料庫已建立。請執行 python app.py --db demo.db')
