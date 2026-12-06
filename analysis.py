from datetime import date, timedelta

def analyze(tasks, availability, today=None):
    today=today or date.today()
    days=[(today+timedelta(days=i)).isoformat() for i in range(7)]
    ranked=[]
    for t in tasks:
        if t['completed']: continue
        d=(date.fromisoformat(t['due'])-today).days
        ranked.append({**t,'remaining':d})
    # 期限優先；同日比較重要程度，再比較工時，最後以 ID 穩定排序。
    # 未填重要程度視為 3；未填工時排在已填工時之後。
    ranked = sorted(ranked, key=lambda t: (
        t['due'],
        -(t['importance'] if t['importance'] is not None else 3),
        t['hours'] is None,
        -(t['hours'] if t['hours'] is not None else 0),
        t['id'],
    ))
    window=[t for t in ranked if 0<=t['remaining']<=6]
    overdue=[t for t in ranked if t['remaining']<0]
    # 使用內建字典、迴圈及 sum，不需要額外分析套件。
    by_due = {day: 0.0 for day in days}
    for task in window:
        if task['hours'] is not None:
            by_due[task['due']] += task['hours']
    total = sum(by_due.values())
    capacity = sum(availability.get(day, 0) for day in days)
    return {'days':days,'ranked':ranked,'daily':[{'date':d,'demand':float(by_due.get(d,0)),'capacity':availability.get(d),'configured':d in availability} for d in days], 'total':total,'capacity':capacity,'missing_hours':sum(t['hours'] is None for t in window),'missing_days':sum(d not in availability for d in days),'overdue':len(overdue),'gap':capacity-total}
