"""Date-level adaptive scheduler; all hours are divisible, not clock appointments."""
from datetime import date, timedelta
from math import ceil
from bisect import bisect_left, bisect_right

TYPES = {
    'short_task': '小考／一般作業',
    'course_task': '期中／期末考／大型報告',
    'major_exam': '長期檢定考／大型考試',
}
# Schedule categories and hard deadlines are separate. A quiz is a hard
# deadline but a homework assignment in the same preparation group may be late.
LEGACY_TYPES = {
    'assignment': 'short_task', 'quiz': 'short_task',
    'midterm': 'course_task', 'final': 'course_task',
    'course_exam': 'course_task', 'project': 'course_task',
}
LEGACY_EXAMS = {'quiz', 'midterm', 'final', 'course_exam', 'major_exam'}
PREP_DAYS = {'short_task': 0, 'course_task': 28, 'major_exam': 60}  # 0 = start today

def canonical_kind(kind):
    return LEGACY_TYPES.get(kind, kind)

def is_hard_deadline(task):
    """Read legacy types safely and honor a saved independent deadline policy."""
    raw_kind=task.get('kind','assignment')
    if canonical_kind(raw_kind)=='major_exam':
        return True
    explicit=task.get('hard_deadline')
    if explicit is not None:
        return explicit in (True,1,'1')
    return raw_kind in LEGACY_EXAMS

def task_label(task):
    course=task.get('course','')
    return f"{course}／{task['name']}" if course else task['name']

DEFAULTS = {'limit': None, 'rest': [], 'buffer': 1, 'session': 60}

def schedule(tasks, preferences=None, today=None):
    today = today or date.today()
    p = {**DEFAULTS, **(preferences or {})}
    limit = p['limit']; rest = set(p['rest']); warnings=[]; jobs=[]; missing=[]; missing_labels=[]
    for t in tasks:
        if t['completed'] or t.get('cancelled'): continue
        due=date.fromisoformat(t['due']); kind=canonical_kind(t.get('kind','assignment')); hard=is_hard_deadline(t)
        if due < today and hard:
            warnings.append(f"{task_label(t)}：固定截止日期已過，不再安排。"); continue
        h=t.get('remaining_hours',t.get('hours'))
        if h is None:
            missing.append(t['name']); missing_labels.append(task_label(t)); continue
        if h <= 0: continue
        overdue=due<today
        recovery=t.get('recovery')
        if overdue and recovery and date.fromisoformat(recovery)<today:
            warnings.append(f"{task_label(t)}：指定的補救期限也已逾期。")
        end=max(today,date.fromisoformat(recovery)) if overdue and recovery else (today+timedelta(days=6) if overdue else due)
        explicit=t.get('start')
        prep=min((end-today).days+1,max(PREP_DAYS.get(kind,1),ceil(h/1.5)))
        start=max(today,date.fromisoformat(explicit)) if explicit else (max(today,end-timedelta(days=prep-1)) if kind!='short_task' and not overdue else today)
        jobs.append(dict(t, h=h, start=start, end=end, due_date=due, overdue=overdue, soft=not explicit, floating=overdue and not recovery, kind=kind, hard_deadline=hard))
    if missing: warnings.append('未填剩餘工時：'+'、'.join(missing_labels)+'；需求估算不完整。')
    last=max([today+timedelta(days=6)]+[j['end'] for j in jobs])
    days=[today+timedelta(days=i) for i in range((last-today).days+1)]
    work=[d for d in days if d.weekday() not in rest]
    # EDF feasibility with release dates; floating overdue work is secondary.
    def allocate(cap, buffer, early=False, balanced=False, recovery_target=False):
        left={j['id']:j['h'] for j in jobs}; plan={d:[] for d in days}; finish={}; late={}
        def deadline(j): return max(today,j['end']-timedelta(days=buffer)) if not j['overdue'] else j['end']
        def key(j):
            # Use recovery deadlines only if a joint plan can satisfy ALL dated jobs.
            priority=(deadline(j),j['floating']) if recovery_target else (j['floating'],deadline(j))
            return (*priority,not j['hard_deadline'],-(j.get('importance') or 3),-left[j['id']],j['id'])
        def work_count(start,end):
            return max(0,bisect_right(work,end)-bisect_left(work,start))
        for d in work:
            avail=cap
            active=sorted([j for j in jobs if left[j['id']]>1e-8 and (j['start']<=d or (early and j['soft'])) and (not j['hard_deadline'] or d<=j['due_date'])],key=key)
            if balanced:
                # Reserve enough capacity for every future deadline, then aim for smooth daily targets.
                target=0
                for j in active:
                    n=work_count(d,deadline(j))
                    target+=left[j['id']]/max(1,n)
                for end in sorted({deadline(j) for j in active}):
                    demand=sum(left[j['id']] for j in jobs if deadline(j)<=end and (recovery_target or not j['floating']))
                    future=max(0,bisect_right(work,end)-bisect_right(work,d))
                    target=max(target,demand-cap*future)
                avail=min(cap,ceil(target*2-1e-9)/2)
            for j in active:
                if avail<=1e-8: break
                h=min(avail,left[j['id']]); left[j['id']]-=h; avail-=h
                plan[d].append({'id':j['id'],'name':j['name'],'course':j.get('course',''),'hours':h,'overdue':d>j['due_date']})
                if d>deadline(j): late[j['id']]=True
                if left[j['id']]<=1e-8: finish[j['id']]=d
        failed=[j for j in jobs if (recovery_target or not j['floating']) and (left[j['id']]>1e-8 or j['id'] in late)]
        return plan,left,finish,failed
    # Find minimum constant capacity (half-hour increments), respecting release dates.
    def minimum(buffer, early=False, recovery_target=False):
        if not jobs: return 0
        hi=ceil(sum(j['h'] for j in jobs)*2); lo=0
        if allocate(hi/2,buffer,early,recovery_target=recovery_target)[3]: return None
        while lo<hi:
            mid=(lo+hi)//2
            if allocate(mid/2,buffer,early,recovery_target=recovery_target)[3]: lo=mid+1
            else: hi=mid
        return lo/2
    required=minimum(0); buffer=p['buffer']; early=False
    floating=any(j['floating'] for j in jobs)
    cap=limit
    if cap is None:
        # Estimate workload including overdue recovery instead of treating it as free.
        cap=minimum(buffer,recovery_target=floating)
        if cap is None:
            cap=minimum(buffer)
            if cap is None:
                cap=required if required is not None else sum(j['h'] for j in jobs)
            if floating:
                joint=minimum(0,recovery_target=True)
                standalone=ceil(sum(j['h'] for j in jobs if j['floating'])/max(1,len([d for d in work if d<=today+timedelta(days=6)]))*2)/2
                cap=max(cap,joint if joint is not None else standalone)
    if limit is None and cap>24:
        warnings.append("需求超過每天24小時，已限制排程容量並標示缺口。")
        cap=24
    if allocate(cap,buffer)[3]:
        if not allocate(cap,buffer,True)[3]: early=True; warnings.append('為避免期限衝突，已提前啟動可彈性開始的任務。')
        else:
            
            if buffer: warnings.append('原定提前完成緩衝無法滿足，已放寬至截止日。')
            buffer=0; early=True
    # Give recovery its seven-day target only if that cannot displace real deadlines.
    recovery_target=floating and not allocate(cap,buffer,early,recovery_target=True)[3]
    baseline=allocate(cap,buffer,early,recovery_target=recovery_target)
    result=allocate(cap,buffer,early,True,recovery_target=recovery_target)
    if result[3] or any(result[1][k]>baseline[1][k]+1e-8 for k in result[1]): result=baseline
    plan,left,finish,failed=result
    for j in jobs:
        if j['id'] in {x['id'] for x in failed}: warnings.append(f"{task_label(j)}：期限風險，無法保證如期完成。")
        if j['floating'] and (left[j['id']]>1e-8 or finish.get(j['id'],j['end'])>j['end']):
            warnings.append(f"{task_label(j)}：無法在預設七天補救目標內完成。")
        if left[j['id']]>1e-8:
            suggestion='固定截止日後不再安排，請調整工作範圍或可用時間。' if j['hard_deadline'] else '請調整限制或期限。'
            warnings.append(f"{task_label(j)}：尚有 {left[j['id']]:.2f} h 未排入，{suggestion}")
    if required is None: warnings.append('以原開始日期計算，有任務在允許的日期內無可工作日，固定工時需求無法估算。')
    if limit is not None and required is not None and required>limit: warnings.append(f'原開始日期下最低固定每日需求 {required:g} h，高於上限 {limit:g} h。')
    # Summaries use the final selected plan (not a trial allocation).
    # Keep results for all dates, so tasks outside the next seven days are visible.
    first={}; scheduled={j['id']: 0.0 for j in jobs}
    for d, entries in plan.items():
        for entry in entries:
            task_id=entry['id']
            first.setdefault(task_id,d)
            scheduled[task_id]+=entry['hours']
    weekly=[]
    for d in days[:7]:
        entries=plan[d]
        for x in entries:
            minutes=x['hours']*60; unit=p['session']; n=int(minutes//unit); rem=minutes-n*unit
            x['sessions']=[unit]*n+([round(rem,2)] if rem>1e-6 else [])
        weekly.append({'date':d.isoformat(),'entries':entries,'hours':sum(x['hours'] for x in entries)})
    # Aggregate all dates, including distant exams, into seven-day blocks.
    forecast=[]
    for i in range(0,len(days),7):
        block=days[i:i+7]; forecast.append((block[0].isoformat(),block[-1].isoformat(),sum(x['hours'] for d in block for x in plan[d])))
    return dict(weekly=weekly,forecast=forecast,required=required,capacity=cap,warnings=warnings,missing=missing,finish=finish,remaining=left,jobs=jobs,first=first,scheduled=scheduled)
