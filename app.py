from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse, urlencode
from html import escape
from datetime import date
from database import Database
from scheduler import schedule, TYPES, canonical_kind, is_hard_deadline
import argparse

CSS='''*{box-sizing:border-box}body{margin:0;background:#f4f6f9;color:#202f3e;font:16px/1.55 Arial,"Noto Sans CJK TC",sans-serif}header{background:#163c55;color:white;padding:18px 34px}header strong{font-size:24px}nav{margin-top:8px}nav a{color:white;margin-right:24px}main{max-width:1130px;margin:22px auto;padding:0 20px}h2{margin:0 0 12px;font-size:23px}h3{margin:8px 0}section{background:white;border:1px solid #d7e1e8;padding:18px;margin-bottom:16px;border-radius:8px}.row{display:flex;gap:14px;flex-wrap:wrap}.row section{flex:1;min-width:150px}.metric{font-size:30px;font-weight:bold;color:#17647a}label{display:inline-block;margin:5px 12px 5px 0}input,select,button{font:inherit;padding:6px 9px;border:1px solid #aebbc6;border-radius:4px}button{background:#17647a;color:white;cursor:pointer}a{color:#17647a}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:8px;border-bottom:1px solid #d7e1e8;text-align:left}th{background:#eef3f6}td form{display:inline}small{color:#546674}.warn{color:#9b431c}.bar{height:10px;background:#17647a;display:inline-block;border-radius:2px}.cap{background:#a6bac6}.notice{border-left:5px solid #17647a;background:#edf6f7;padding:14px 18px}.notice p{margin:5px 0}.notice-warn{border-left-color:#9b431c;background:#fff6ed}.schedule-cell{min-width:140px}.table-wrap{overflow-x:auto}.danger{background:#a33b31;border-color:#a33b31}.course-confirm{border:1px solid #c9756d;background:#fff4f2;padding:16px;margin-top:16px;border-radius:6px}.course-rename-input{min-width:130px;width:min(250px,100%)}'''
def deadline_label(days):
    if days < 0:
        return f'已逾期 {-days} 天'
    if days == 0:
        return '今日截止'
    return f'剩餘 {days} 天'

def e(x): return escape(str(x),quote=True)
def field(name, label, value='', typ='text', extra=''):
    return f'<label>{label}<br><input name="{name}" type="{typ}" value="{e(value)}" {extra}></label>'
def post(action, label, **values):
    hidden=''.join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k,v in values.items())
    return f'<form method="post" action="/{action}">{hidden}<button>{label}</button></form>'
# Every page derives the current plan from saved tasks and preferences.
# POST -> redirect -> GET: no separate scheduling button or stale plan table.
UPDATE_MESSAGES = {
    'save': '任務已儲存',
    'course_rename': '課程名稱已更新',
    'course_delete': '課程及其所屬任務已刪除',
    'complete': '任務完成狀態已更新',
    'delete': '任務已刪除',
    'progress': '剩餘工時已更新',
    'cancel': '任務安排狀態已更新',
    'preferences': '排程偏好已儲存',
}

def schedule_feedback(a, updated):
    if updated == 'course':
        return '<section class="notice" role="status">課程已新增，可開始建立任務。</section>'
    if updated not in UPDATE_MESSAGES:
        return ''
    planned=sum(a['scheduled'].values())
    partial=sum(a['remaining'].values())
    count=sum(h>1e-8 for h in a['scheduled'].values())
    cls='notice notice-warn' if a['warnings'] else 'notice'
    summary=f'目前已排入 {count} 項任務、共 {planned:.2f} h；未來七天 {sum(d["hours"] for d in a["weekly"]):.2f} h。'
    if partial>1e-8:
        summary+=f' 尚有 {partial:.2f} h 未排入。'
    if a['missing']:
        summary+=f' {len(a["missing"])} 項任務缺少工時，暫未排程。'
    if a['warnings']:
        summary+=' <a href="#schedule-warnings">查看期限及資料提醒</a>。'
    return (f'<section class="{cls}" role="status"><strong>{UPDATE_MESSAGES[updated]}，已自動重新排程。</strong>'
            f'<p>{summary}</p><a href="#weekly">查看本週排程</a>　<a href="/">查看完整排程總覽</a></section>')

def schedule_warnings(a):
    messages=''.join(f'<p class="warn">{e(w)}</p>' for w in a['warnings'])
    if not messages:
        messages=('<p>已知工時未發現期限衝突；不代表實際時間一定足夠。</p>'
                  if a['jobs'] else '<p>目前沒有需排程的任務。</p>')
    return '<section id="schedule-warnings"><h2>期限及資料提醒</h2>'+messages+'</section>'

def weekly_table(a):
    week=a['weekly']
    html=('<section id="weekly"><h2>未來七天建議排程</h2><p>以日期及工作時段呈現，不指定實際鐘點。</p>'
          '<div class="table-wrap"><table><tr><th>日期</th><th>總工時</th><th>建議任務／工作時段</th></tr>')
    scale=max(1,max(d['hours'] for d in week))
    for d in week:
        entries='<br>'.join(f'{e(x["course"])}／{e(x["name"])}：{x["hours"]:.2f} h（'+
                            ' + '.join(f'{m:g}' for m in x['sessions'])+' 分鐘）'+
                            ('【補救】' if x['overdue'] else '') for x in d['entries']) or '無安排'
        html+=f'<tr><td>{d["date"]}</td><td>{d["hours"]:.2f} h <span class="bar" style="width:{d["hours"]/scale*100}px"></span></td><td>{entries}</td></tr>'
    return html+'</table></div></section>'

def task_plan(t, a, today):
    if t.get('cancelled'):
        return '已取消安排'
    if t['completed']:
        return '已完成'
    if t['id'] not in a['scheduled']:
        if is_hard_deadline(t) and date.fromisoformat(t['due'])<today:
            return '固定期限已結束'
        if t.get('remaining_hours') is None:
            return '<span class="warn">未填工時，尚未排入</span>'
        return '剩餘工時為 0 h<br><small>可在學習進度重新填寫</small>'
    i=t['id']; planned=a['scheduled'][i]; left=a['remaining'][i]
    out=f'已排 {planned:.2f} / {planned+left:.2f} h'
    if i in a['first']:
        out+=f'<br><small>首次建議安排：{a["first"][i].isoformat()}</small>'
    if i in a['finish']:
        out+=f'<br><small>預計完成：{a["finish"][i].isoformat()}</small>'
    if left>1e-8:
        out+=f'<br><span class="warn">尚有 {left:.2f} h 未排入</span>'
    return out

def course_management(courses, tasks, confirm_course=None):
    out='<section><h2>課程管理</h2><form method="post" action="/course">'+field('name','新增課程名稱',extra='required')+'<button>新增課程</button></form>'
    if not courses:
        return out+'<p>目前沒有課程，請先新增課程。</p></section>'
    out+='<div class="table-wrap"><table><tr><th>課程名稱</th><th>任務數</th><th>更改名稱</th><th>刪除</th></tr>'
    for c in courses:
        cid=c['id']; count=sum(t['course_id']==cid for t in tasks)
        out+=f'<tr><td>{e(c["name"])}</td><td>{count}</td><td><form method="post" action="/course_rename"><input type="hidden" name="id" value="{cid}"><input class="course-rename-input" aria-label="課程新名稱" name="name" value="{e(c["name"])}" required> <button>更改名稱</button></form></td><td><form method="get" action="/tasks#course-delete-confirm"><input type="hidden" name="delete_course" value="{cid}"><button class="danger">刪除課程</button></form></td></tr>'
    out+='</table></div>'
    if confirm_course is not None:
        c=next((c for c in courses if c['id']==confirm_course),None)
        if c is None:
            out+='<p class="warn" role="alert">找不到指定課程，可能已刪除。</p>'
        else:
            linked=[t for t in tasks if t['course_id']==c['id']]
            ids=','.join(str(t['id']) for t in linked)
            out+=f'<div id="course-delete-confirm" class="course-confirm"><h3>確認刪除：{e(c["name"])}</h3><p class="warn">此操作會永久刪除該課程及其 {len(linked)} 項任務（包含已完成或取消的任務）與學習進度，無法復原。</p>'
            if linked:
                out+='<ul>'+''.join(f'<li>{e(t["name"])} — {e(t["due"])}</li>' for t in linked)+'</ul>'
            out+=f'<form method="post" action="/course_delete"><input type="hidden" name="id" value="{c["id"]}"><input type="hidden" name="expected_name" value="{e(c["name"])}"><input type="hidden" name="expected_task_ids" value="{ids}"><label><input type="checkbox" name="confirm" value="1" required> 我確認刪除課程與上述任務</label><button class="danger">確認永久刪除</button>　<a href="/tasks">取消</a></form></div>'
    return out+'</section>'

def task_editor(courses,t,today):
    opts=''.join(f'<option value="{c["id"]}" '+('selected' if c['id']==t.get('course_id') else '')+f'>{e(c["name"])}</option>' for c in courses)
    kind=canonical_kind(t.get('kind','assignment'))
    selected_policy=str(int(is_hard_deadline(t))) if t else ''
    kind_options=''.join(f'<option value="{k}" '+('selected' if k==kind else '')+f'>{e(v)}</option>' for k,v in TYPES.items())
    policies=[('', '請選擇'),('0','可補救（作業／報告）'),('1','固定截止（考試等）')]
    policy_options=''.join(f'<option value="{k}" '+('selected' if k==selected_policy else '')+f'>{v}</option>' for k,v in policies)
    recovery_value=(t.get('recovery') or '') if not is_hard_deadline(t) else ''
    disabled='' if courses else ' disabled'
    out=(f'<section><h2>{"修改" if t else "新增"}任務</h2><form method="post" action="/save" id="task-editor">'
         f'<input type="hidden" name="id" value="{t.get("id","")}"><label>課程<br><select name="course_id" required{disabled}>{opts}</select></label>'
         +field('name','任務名稱',t.get('name',''),extra='required')
         +field('due','截止日期',t.get('due',today.isoformat()),'date','required')
         +field('importance','重要程度（選填）',t.get('importance') or '','number','min="1" max="5"')
         +field('hours','預估工時（供自動排程，未知可留空）',t['hours'] if t.get('hours') is not None else '','number','min="0" step="any"')
         +f'<label>任務類型<br><select name="kind">{kind_options}</select></label>'
         +f'<label>截止後是否可補救<br><select name="hard_deadline" required>{policy_options}</select></label>'
         +field('start','最早開始日（選填）',t.get('start') or '', 'date')
         +field('recovery','補救期限（選填）',recovery_value,'date')
         +f'<button{disabled}>儲存任務</button></form>')
    if not courses:
        out+='<p class="warn">請先新增課程，再新增任務。</p>'
    out+='<small>小考／作業立即開始；期中／期末考／大型報告預設準備 28 天；長期檢定考／大型考試預設準備 60 天且固定截止。可依工時延長或指定最早開始日。未填工時暫不排入。</small>'
    # The server enforces these rules even when JavaScript is disabled.
    out+="""<script>
    (function() {
      const form=document.getElementById('task-editor');
      const kind=form.elements.kind, policy=form.elements.hard_deadline, recovery=form.elements.recovery;
      function sync() {
        const forced=kind.value==='major_exam';
        if (forced) policy.value='1';
        policy.disabled=forced;
        recovery.disabled=forced || policy.value==='1';
      }
      kind.addEventListener('change',sync);
      policy.addEventListener('change',sync);
      sync();
    })();
    </script></section>"""
    return out

def page(db, view='home', edit=None, error='', updated='', confirm_course=None):
    tasks=db.tasks(); courses=db.courses(); p=db.preferences(); today=date.today(); a=schedule(tasks,p,today)
    head='''<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>智慧學習排程 Ver3.3</title><style>'''+CSS+'''</style><header><strong>大學生學習負擔分析與智慧排程</strong> <small style="color:white">Ver3.3</small><nav><a href="/">首頁／排程總覽</a><a href="/tasks">課程與任務</a><a href="/progress">學習進度</a><a href="/time">偏好設定</a></nav></header><main>'''
    if error: head+=f'<section class="warn" role="alert">{e(error)}</section>'
    else: head+=schedule_feedback(a,updated)
    if view=='tasks':
        t=next((t for t in tasks if t['id']==edit),{})
        head+=course_management(courses,tasks,confirm_course)
        head+=task_editor(courses,t,today)
        head+='<section><h2>所有任務</h2><div class="table-wrap"><table><tr><th>課程</th><th>任務</th><th>截止日期</th><th>重要程度</th><th>原估工時</th><th>自動排程結果</th><th>狀態／操作</th></tr>'
        for t in tasks:
            head+=f'<tr><td>{e(t["course"])}</td><td>{e(t["name"])}<br><small>{e(TYPES.get(canonical_kind(t.get("kind","assignment")),"未知類型"))}<br>{"固定截止" if is_hard_deadline(t) else "可補救"}</small></td><td>{t["due"]}</td><td>{e(t["importance"] if t["importance"] is not None else "未填")}</td><td>{e(t["hours"] if t["hours"] is not None else "未填")}</td><td class="schedule-cell">{task_plan(t,a,today)}</td><td><a href="/tasks?edit={t["id"]}">修改</a>　'+post('complete','恢復' if t['completed'] else '完成',id=t['id'],completed=1-t['completed'])+' '+post('delete','刪除',id=t['id'])+'</td></tr>'
        head+='</table></div></section>'
        head+=schedule_warnings(a)+weekly_table(a)
    elif view=='time':
        head+='<section><h2>排程偏好</h2><p>不填每日上限即可自動推算；休息日不安排工作。舊版逐日容量不再使用。</p><form method="post" action="/preferences">'+field('limit','每日工時上限',p['limit'] if p['limit'] is not None else '', 'number','min="0" max="24" step="any"')
        head+='<p>固定休息日：'+''.join(f'<label><input type="checkbox" name="rest{i}" value="1" '+('checked' if i in p['rest'] else '')+f'>星期{n}</label>' for i,n in enumerate('一二三四五六日'))+'</p>'
        for k,label,options in [('buffer','提前完成天數',[0,1,2]),('session','建議工作時段（分鐘）',[30,45,60,90])]:
            head+=f'<label>{label}<br><select name="{k}">'+''.join(f'<option value="{v}" '+('selected' if v==p[k] else '')+f'>{v}</option>' for v in options)+'</select></label>'
        head+='<button>儲存設定</button></form></section>'
        head+=schedule_warnings(a)+weekly_table(a)
    elif view=='progress':
        head+='<section><h2>學習進度</h2><p>更新剩餘工時（不是累計已讀時間），系統立即重新排程。填寫 0 代表完成；恢復任務時會帶回完成前的剩餘工時。</p><table><tr><th>任務</th><th>原估工時</th><th>剩餘工時</th><th>狀態</th></tr>'
        for t in tasks:
            h=t['remaining_hours']; status='已取消' if t['cancelled'] else '已完成' if t['completed'] else '進行中'
            head+=f'<tr><td>{e(t["course"])}／{e(t["name"])}</td><td>{e(t["hours"]) if t["hours"] is not None else "未知"}</td><td><form method="post" action="/progress"><input type="hidden" name="id" value="{t["id"]}">'+field('remaining','',h if h is not None else '', 'number','min="0" step="any" required')+f'<button>更新</button></form></td><td>{status} '+post('cancel','恢復安排' if t['cancelled'] else '取消安排',id=t['id'],value=1-t['cancelled'])+'</td></tr>'
        head+='</table></section>'
        head+=schedule_warnings(a)+weekly_table(a)
    else:
        week=a['weekly']; required=a['required']; head+='<div class="row">'
        for label,value in [('今日建議工時',f'{week[0]["hours"]:.2f} h'),('七天建議工時',f'{sum(d["hours"] for d in week):.2f} h'),('最低固定每日需求（原期限）',f'{required:g} h' if required is not None else '不可行'),('排程每日容量',f'{a["capacity"]:g} h')]:
            head+=f'<section><small>{label}</small><div class="metric">{value}</div></section>'
        head+='</div>'+schedule_warnings(a)+weekly_table(a)
        head+='<section><h2>長期負荷預估（每七天）</h2><table><tr><th>期間</th><th>已排工時</th></tr>'
        for start,end,h in a['forecast']: head+=f'<tr><td>{start} ～ {end}</td><td>{h:.2f} h</td></tr>'
        head+='</table></section><section><h2>任務預計完成日期</h2><table><tr><th>課程</th><th>任務</th><th>原期限</th><th>首次建議安排</th><th>預計完成</th></tr>'
        for j in a['jobs']:
            head+=f'<tr><td>{e(j["course"])}</td><td>{e(j["name"])}</td><td>{j["due"]}</td><td>{a["first"].get(j["id"],"未排入")}</td><td>{a["finish"].get(j["id"],"未完整排入")}</td></tr>'
        head+='</table></section>'
    return (head+'</main></html>').encode('utf-8')
class Handler(BaseHTTPRequestHandler):
    def respond(self,body,status=200):
        self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urlparse(self.path); view={'/':'home','/tasks':'tasks','/time':'time','/calendar':'calendar','/progress':'progress'}.get(u.path,'home'); q=parse_qs(u.query)
        self.respond(page(self.server.db,view,int(q['edit'][0]) if q.get('edit') and q['edit'][0].isdigit() else None,updated=q.get('updated',[''])[0],
                          confirm_course=int(q['delete_course'][0]) if q.get('delete_course') and q['delete_course'][0].isdigit() else None))
    def do_POST(self):
        db=self.server.db; q=parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode(),keep_blank_values=True); v={k:x[0] for k,x in q.items()}; action=self.path; target='/tasks'
        try:
            if action=='/course': db.add_course(v['name'])
            elif action=='/course_rename': db.rename_course(v['id'],v['name'])
            elif action=='/course_delete':
                if v.get('confirm')!='1': raise ValueError('請先確認刪除課程及其任務')
                expected_ids=[int(i) for i in v['expected_task_ids'].split(',') if i]
                db.delete_course(v['id'],v['expected_name'],expected_ids)
            elif action=='/save': db.save_task(v['course_id'],v['name'],v['due'],v['importance'],v['hours'],v['id'] or None,v.get('kind','assignment'),v.get('start',''),v.get('recovery',''),v.get('hard_deadline'))
            elif action=='/complete': db.set_completed(v['id'],v['completed'])
            elif action=='/delete': db.delete(v['id'])
            elif action=='/progress':
                target='/progress'; db.progress(v['id'],v['remaining'])
            elif action=='/cancel':
                target='/progress'; db.cancel(v['id'],v['value'])
            elif action=='/preferences':
                target='/time'; db.save_preferences(v['limit'],[i for i in range(7) if f'rest{i}' in v],v['buffer'],v['session'])
            elif action=='/availability':
                target='/time'
                db.set_availability_batch({day: hours for day, hours in v.items() if hours.strip()})
            else:
                self.respond(b'Not found',404); return
            updated=action.lstrip('/')
            if updated in UPDATE_MESSAGES or updated=='course': target+='?'+urlencode({'updated':updated})
            self.send_response(303); self.send_header('Location',target); self.send_header('Cache-Control','no-store'); self.end_headers()
        except Exception as ex: self.respond(page(db,{'/time':'time','/progress':'progress'}.get(target,'tasks'),error=str(ex)),400)
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--db',default='study.db'); p.add_argument('--port',type=int,default=8765); args=p.parse_args()
    server=HTTPServer(('127.0.0.1',args.port),Handler); server.db=Database(args.db)
    print(f'http://127.0.0.1:{args.port}',flush=True); server.serve_forever()
