from datetime import date, timedelta

today = date.today()
tasks = [
    {'name': 'Python 作業', 'due': today + timedelta(days=1), 'hours': 8, 'completed': False},
    {'name': '期末考', 'due': today + timedelta(days=3), 'hours': 9, 'completed': False},
    {'name': '閱讀心得', 'due': today + timedelta(days=5), 'hours': 4, 'completed': False},
    {'name': '下週報告', 'due': today + timedelta(days=8), 'hours': 5, 'completed': False},
]
availability = [2, 2, 2, 2, 2, 2, 2]
end = today + timedelta(days=6)
week = []
for task in tasks:
    if not task['completed'] and today <= task['due'] <= end:
        week.append(task)
        print(task['name'], task['due'], task['hours'])
demand = sum(task['hours'] for task in week if task['hours'] is not None)
capacity = sum(availability)
print(f'預估工時：{demand:g} 小時')
print(f'可用時間：{capacity:g} 小時')
print(f"未填工時：{sum(task['hours'] is None for task in week)} 項")
if demand > capacity:
    print(f'已知工時超出容量 {demand-capacity:g} 小時')
else:
    print(f'已知剩餘容量 {capacity-demand:g} 小時')
