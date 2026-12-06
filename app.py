from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from html import escape
from datetime import date
from database import Database
from analysis import analyze
import argparse

CSS='''*{box-sizing:border-box}body{margin:0;background:#f4f6f9;color:#202f3e;font:16px/1.55 Arial,"Noto Sans CJK TC",sans-serif}header{background:#163c55;color:white;padding:18px 34px}header strong{font-size:24px}nav{margin-top:8px}nav a{color:white;margin-right:24px}main{max-width:1130px;margin:22px auto;padding:0 20px}h2{margin:0 0 12px;font-size:23px}h3{margin:8px 0}section{background:white;border:1px solid #d7e1e8;padding:18px;margin-bottom:16px;border-radius:8px}.row{display:flex;gap:14px;flex-wrap:wrap}.row section{flex:1;min-width:150px}.metric{font-size:30px;font-weight:bold;color:#17647a}label{display:inline-block;margin:5px 12px 5px 0}input,select,button{font:inherit;padding:6px 9px;border:1px solid #aebbc6;border-radius:4px}button{background:#17647a;color:white;cursor:pointer}a{color:#17647a}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:8px;border-bottom:1px solid #d7e1e8;text-align:left}th{background:#eef3f6}td form{display:inline}small{color:#546674}.warn{color:#9b431c}.bar{height:10px;background:#17647a;display:inline-block;border-radius:2px}.cap{background:#a6bac6}'''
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
def page(db, view='home', edit=None, error=''):
    tasks=db.tasks(); courses=db.courses(); a=analyze(tasks,db.availability())
    head='''<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>學習負擔分析系統</title><style>'''+CSS+'''</style><header><strong>大學生學習負擔分析與智慧排程</strong><nav><a href="/">首頁／分析</a><a href="/tasks">課程與任務</a><a href="/time">可用時間設定</a></nav></header><main>'''
    if error: head+=f'<section class="warn">{e(error)}</section>'
    if view=='tasks':
        t=next((t for t in tasks if t['id']==edit),{})
        opts=''.join(f'<option value="{c["id"]}" '+('selected' if c['id']==t.get('course_id') else '')+f'>{e(c["name"])}</option>' for c in courses)
        head+='<section><h2>課程管理</h2><form method="post" action="/course">'+field('name','新增課程名稱',extra='required')+'<button>新增課程</button></form></section>'
        head+=f'<section><h2>{"修改" if t else "新增"}任務</h2><form method="post" action="/save"><input type="hidden" name="id" value="{t.get("id","")}"><label>課程<br><select name="course_id" required>{opts}</select></label>'+field('name','任務名稱',t.get('name',''),extra='required')+field('due','截止日期',t.get('due',date.today().isoformat()),'date','required')+field('importance','重要程度（選填）',t.get('importance') or '','number','min="1" max="5"')+field('hours','預估工時（選填）',t['hours'] if t.get('hours') is not None else '','number','min="0" step="any"')+'<button>儲存任務</button></form></section>'
        head+='<section><h2>所有任務</h2><table><tr><th>課程</th><th>任務</th><th>截止日期</th><th>重要程度</th><th>工時</th><th>狀態／操作</th></tr>'
        for t in tasks:
            head+=f'<tr><td>{e(t["course"])}</td><td>{e(t["name"])}</td><td>{t["due"]}</td><td>{e(t["importance"] if t["importance"] is not None else "未填")}</td><td>{e(t["hours"] if t["hours"] is not None else "未填")}</td><td><a href="/tasks?edit={t["id"]}">修改</a>　'+post('complete','恢復' if t['completed'] else '完成',id=t['id'],completed=1-t['completed'])+' '+post('delete','刪除',id=t['id'])+'</td></tr>'
        head+='</table></section>'
    elif view=='time':
        head+='<section><h2>未來七天可用時間設定</h2><p>設定每日可投入課業的小時數，未設定的日期不計入已知容量。</p><form method="post" action="/availability">'
        for day in a['daily']: head+=field(day['date'],day['date'],day['capacity'] if day['configured'] else '','number','min="0" max="24" step="any"')
        head+='<button>儲存時間</button></form></section>'
    else:
        head+=f'<h2>未來七天總覽 <small>{a["days"][0]} 至 {a["days"][-1]}</small></h2><div class="row">'
        for label,value in [('已知需求工時',f'{a["total"]:g} 小時'),('已設定可用時間',f'{a["capacity"]:g} 小時'),('已知容量差',f'{a["gap"]:+g} 小時'),('逾期未完成',f'{a["overdue"]} 項')]: head+=f'<section><small>{label}</small><div class="metric">{value}</div></section>'
        if a['gap'] < 0:
            head+=f'<p class="warn">已知需求超出已設定容量 {-a["gap"]:g} 小時。</p>'
        else:
            head+=f'<p>已知剩餘容量 {a["gap"]:g} 小時（不保證各任務均能如期完成）。</p>'
        head+=f'</div><section><h2>每日截止工時與可用時間</h2><small>深色：截止工時；淺色：可用時間。工時未分配至實際讀書日期。</small><p class="warn">未填工時 {a["missing_hours"]} 項；未設定容量 {a["missing_days"]} 天。資料不完整時差額僅供參考。</p><table>'
        scale=max([1]+[max(d['demand'],d['capacity'] or 0) for d in a['daily']])
        for d in a['daily']:
            cap=d['capacity']; dem=d['demand']; head+=f'<tr><td>{d["date"]}</td><td>需求 {dem:g} h <span class="bar" style="width:{dem/scale*180}px"></span></td><td>可用 {str(cap)+" h" if cap is not None else "未設定"} <span class="bar cap" style="width:{(cap or 0)/scale*180}px"></span></td></tr>'
        head+='</table></section><section><h2>建議處理順序</h2><small>截止日由早至晚；同日依重要程度、預估工時由高至低（未填工時最後）。</small><table><tr><th>順序</th><th>課程／任務</th><th>截止日</th><th>剩餘天數</th><th>重要程度</th><th>工時</th></tr>'
        for i,t in enumerate(a['ranked'],1): head+=f'<tr><td>{i}</td><td>{e(t["course"])}／{e(t["name"])}</td><td>{t["due"]}</td><td>{deadline_label(t["remaining"])}</td><td>{e(t["importance"] if t["importance"] is not None else "未填（預設3）")}</td><td>{e(t["hours"] if t["hours"] is not None else "未填")}</td></tr>'
        head+='</table></section>'
    return (head+'</main></html>').encode('utf-8')
class Handler(BaseHTTPRequestHandler):
    def respond(self,body,status=200):
        self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urlparse(self.path); view={'/':'home','/tasks':'tasks','/time':'time'}.get(u.path,'home'); q=parse_qs(u.query)
        self.respond(page(self.server.db,view,int(q['edit'][0]) if q.get('edit') and q['edit'][0].isdigit() else None))
    def do_POST(self):
        db=self.server.db; q=parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode(),keep_blank_values=True); v={k:x[0] for k,x in q.items()}; action=self.path; target='/tasks'
        try:
            if action=='/course': db.add_course(v['name'])
            elif action=='/save': db.save_task(v['course_id'],v['name'],v['due'],v['importance'],v['hours'],v['id'] or None)
            elif action=='/complete': db.set_completed(v['id'],v['completed'])
            elif action=='/delete': db.delete(v['id'])
            elif action=='/availability':
                target='/time'
                db.set_availability_batch({day: hours for day, hours in v.items() if hours.strip()})
            else:
                self.respond(b'Not found',404); return
            self.send_response(303); self.send_header('Location',target); self.end_headers()
        except Exception as ex: self.respond(page(db,'time' if target=='/time' else 'tasks',error=str(ex)),400)
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--db',default='study.db'); p.add_argument('--port',type=int,default=8765); args=p.parse_args()
    server=HTTPServer(('127.0.0.1',args.port),Handler); server.db=Database(args.db)
    print(f'http://127.0.0.1:{args.port}',flush=True); server.serve_forever()
