from datetime import date, timedelta

today = date.today()
tasks = [
    {'name': 'Python 作業', 'due': today + timedelta(days=2), 'importance': 5, 'hours': 3, 'completed': False},
    {'name': '閱讀心得', 'due': today + timedelta(days=5), 'importance': 3, 'hours': 2, 'completed': False},
    {'name': '期末考', 'due': today + timedelta(days=1), 'importance': 5, 'hours': 8, 'completed': False},
]
ranked = []
for task in tasks:
    if task['completed']:
        continue
    days = (task['due'] - today).days
    ranked.append({**task, 'remaining': days})

# 截止日優先，同日比較重要程度與工時；缺值工時排在最後。
ranked.sort(key=lambda t: (
    t['due'],
    -(t['importance'] if t['importance'] is not None else 3),
    t['hours'] is None,
    -(t['hours'] if t['hours'] is not None else 0),
))
for i, task in enumerate(ranked, 1):
    print(f"{i}. {task['name']}｜剩餘 {task['remaining']} 天")
