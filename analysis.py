from datetime import date, timedelta
import pandas as pd

def analyze(tasks, availability, today=None):
    today=today or date.today()
    days=[(today+timedelta(days=i)).isoformat() for i in range(7)]
    ranked=[]
    for t in tasks:
        if t['completed']: continue
        d=(date.fromisoformat(t['due'])-today).days
        importance=t['importance'] if t['importance'] is not None else 3
        h=t['hours'] if t['hours'] is not None else 0
        score=60/(max(d,0)+1)+8*importance+min(h,10)
        ranked.append({**t,'remaining':d,'score':score})
    ranked.sort(key=lambda t:(t['remaining']>=0,-t['score'],t['due'],t['id']))
    window=[t for t in ranked if 0<=t['remaining']<=6]
    overdue=[t for t in ranked if t['remaining']<0]
    df=pd.DataFrame(window, columns=['due','hours'])
    known=df.dropna(subset=['hours'])
    by_due=known.groupby('due')['hours'].sum().to_dict()
    total=float(known['hours'].sum()); capacity=sum(availability.get(d,0) for d in days)
    return {'days':days,'ranked':ranked,'daily':[{'date':d,'demand':float(by_due.get(d,0)),'capacity':availability.get(d),'configured':d in availability} for d in days], 'total':total,'capacity':capacity,'missing_hours':sum(t['hours'] is None for t in window),'missing_days':sum(d not in availability for d in days),'overdue':len(overdue),'gap':capacity-total}
