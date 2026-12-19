"""Regression tests for automatic scheduling after saving forms."""
import re
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from urllib.parse import urlencode

from app import Handler
from database import Database


class AutoScheduleHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        ready = threading.Event()
        def run():
            self.server.db = Database(Path(self.temp.name) / 'test.db')
            ready.set()
            try:
                self.server.serve_forever()
            finally:
                self.server.db.conn.close()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        self.assertTrue(ready.wait(5))
        self.client = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        self.today = date.today()
        self.assertIn('課程已新增', self.post('/course', {'name': '物理'}))

    def tearDown(self):
        self.client.close()
        self.server.shutdown()
        self.thread.join(5)
        self.server.server_close()
        self.temp.cleanup()

    def request(self, method, path, data=None):
        self.client.request(method, path,
                            urlencode(data) if data is not None else None,
                            {'Content-Type': 'application/x-www-form-urlencoded'})
        r = self.client.getresponse()
        return r.status, r.getheader('Location'), r.read().decode('utf-8')

    def get(self, path):
        status, _, body = self.request('GET', path)
        self.assertEqual(status, 200)
        return body

    def post(self, path, data):
        status, location, body = self.request('POST', path, data)
        self.assertEqual(status, 303, body)
        self.assertIsNotNone(location)
        return self.get(location)

    def save(self, name, hours, days, task_id='', **fields):
        return self.post('/save', {'id': task_id, 'course_id': 1, 'name': name,
                                  'due': (self.today + timedelta(days=days)).isoformat(),
                                  'importance': '3', 'hours': hours, **fields})

    def week(self, html):
        return html.split('<h2>未來七天建議排程</h2>', 1)[1].split('</section>', 1)[0]

    def daily(self, html):
        matches = re.findall(r'<tr><td>\d{4}-\d{2}-\d{2}</td><td>([0-9.]+) h', self.week(html))
        self.assertEqual(len(matches), 7)
        return [float(n) for n in matches]

    def test_save_recalculates_and_shows_changed_daily_hours(self):
        self.assertEqual(self.daily(self.get('/')), [0]*7)
        a = self.save('普通物理作業', 6, 3)
        self.assertIn('任務已儲存，已自動重新排程', a)
        self.assertIn('已排 6.00 / 6.00 h', a)
        self.assertIn('普通物理作業', self.week(self.get('/')))
        self.assertEqual(self.daily(self.get('/')), [2,2,2,0,0,0,0])
        b = self.save('近代物理作業', 3, 1)
        self.assertEqual(self.daily(self.get('/')), [3,3,3,0,0,0,0])
        self.assertIn('目前已排入 2 項任務、共 9.00 h', b)
        self.assertIn('近代物理作業', self.week(self.get('/')))
        self.assertIn((self.today+timedelta(days=3)).isoformat(), b)

    def test_edit_and_missing_hours(self):
        empty = self.save('未知工時', '', 3)
        self.assertIn('未填工時，尚未排入', empty)
        self.assertIn('1 項任務缺少工時', empty)
        self.assertIn('未填剩餘工時：物理／未知工時', self.get('/'))
        self.assertEqual(sum(self.daily(self.get('/'))), 0)
        filled = self.save('未知工時', 4, 3, task_id=1)
        self.assertIn('已排 4.00 / 4.00 h', filled)
        self.assertEqual(sum(self.daily(self.get('/'))), 4)
        self.assertNotIn('未填剩餘工時：物理／未知工時', self.get('/'))

    def test_progress_cancel_restore_and_delete(self):
        self.save('待辦', 6, 3)
        progress = self.post('/progress', {'id': 1, 'remaining': 2})
        self.assertIn('剩餘工時已更新，已自動重新排程', progress)
        self.assertEqual(sum(self.daily(self.get('/'))), 2)
        cancelled = self.post('/cancel', {'id': 1, 'value': 1})
        self.assertEqual(sum(self.daily(self.get('/'))), 0)
        restored = self.post('/cancel', {'id': 1, 'value': 0})
        self.assertEqual(sum(self.daily(self.get('/'))), 2)
        complete = self.post('/complete', {'id': 1, 'completed': 1})
        self.assertEqual(sum(self.daily(self.get('/'))), 0)
        reopened = self.post('/complete', {'id': 1, 'completed': 0})
        self.assertEqual(sum(self.daily(self.get('/'))), 2)
        deleted = self.post('/delete', {'id': 1})
        self.assertIn('任務已刪除，已自動重新排程', deleted)
        self.assertEqual(sum(self.daily(self.get('/'))), 0)

    def test_limit_reports_partial_plan(self):
        self.save('急迫任務', 20, 0)
        body = self.post('/preferences', {'limit': 1, 'buffer': 0, 'session': 60})
        self.assertIn('排程偏好已儲存，已自動重新排程', body)
        self.assertIn('期限風險', self.get('/'))
        self.assertIn('尚有 13.00 h 未排入', body)
        self.assertEqual(self.daily(self.get('/')), [1]*7)
        self.assertIn('已排 7.00 / 20.00 h', self.get('/tasks'))

    def test_distant_exam_visible_even_outside_week(self):
        body = self.save('遠期期末考', 40, 99, kind='final')
        self.assertIn('已排 40.00 / 40.00 h', body)
        self.assertIn('首次建議安排：', body)
        self.assertIn('預計完成：', body)
        self.assertEqual(sum(self.daily(self.get('/'))), 0)
        self.assertIn('共 40.00 h；未來七天 0.00 h', body)

    def test_duplicate_navigation_removed_but_legacy_route_works(self):
        body = self.get('/')
        self.assertNotIn('href="/calendar"', body)
        self.assertIn('首頁／排程總覽', body)
        self.assertEqual(self.daily(body), self.daily(self.get('/calendar')))

    def test_same_exam_name_in_two_courses_is_distinguishable(self):
        self.post('/course', {'name': '近代物理'})
        self.save('期末考', 2, 3, kind='course_exam')
        self.save('期末考', 3, 4, kind='course_exam', course_id=2)
        homepage=self.get('/')
        table=homepage.split('<h2>任務預計完成日期</h2>',1)[1]
        self.assertIn('<th>課程</th><th>任務</th>',table)
        self.assertIn('<td>物理</td><td>期末考</td>',table)
        self.assertIn('<td>近代物理</td><td>期末考</td>',table)
        self.assertIn('物理／期末考',self.week(homepage))
        self.assertIn('近代物理／期末考',self.week(homepage))

    def test_new_category_menu_and_previous_kind(self):
        html=self.get('/tasks')
        menu=html.split('<select name="kind">',1)[1].split('</select>',1)[0]
        self.assertIn('期中／期末考／大型報告',menu)
        self.assertIn('小考／一般作業',menu)
        self.assertIn('長期檢定考／大型考試',menu)
        self.assertNotIn('value="midterm"',menu)
        self.assertNotIn('value="final"',menu)
        self.assertEqual(menu.count('<option'),3)
        self.save('舊期末考',2,3,kind='final')
        self.assertIn('value="course_task" selected', self.get('/tasks?edit=1'))
        self.assertIn('value="1" selected>固定截止',self.get('/tasks?edit=1'))
        major=self.save('多益',40,99,kind='major_exam')
        self.assertIn('已排 40.00 / 40.00 h',major)
        self.assertIn('長期檢定考／大型考試',major)

    def test_exam_shortfall_and_completion_remaining(self):
        self.save('期末考',8,0,kind='course_exam')
        body=self.post('/preferences', {'limit':2,'buffer':0,'session':60})
        self.assertEqual(self.daily(self.get('/')),[2,0,0,0,0,0,0])
        self.assertIn('尚有 6.00 h 未排入',body)
        taskpage=self.get('/tasks')
        self.assertIn('已排 2.00 / 8.00 h',taskpage)
        self.assertNotIn('預計完成：',taskpage)
        self.post('/progress',{'id':1,'remaining':3})
        completed=self.post('/progress',{'id':1,'remaining':0})
        self.assertEqual(sum(self.daily(self.get('/'))),0)
        self.assertIn('name="remaining" type="number" value="0.0"',completed)
        self.assertIn('已完成',completed)
        reopened=self.post('/complete',{'id':1,'completed':0})
        self.assertIn('已排 2.00 / 3.00 h',reopened)
        self.assertIn('name="remaining" type="number" value="3.0"',self.get('/progress'))

    def test_course_rename_preserves_task_progress_and_schedule(self):
        self.save('期末考',6,3,kind='course_task',hard_deadline=1)
        self.post('/progress',{'id':1,'remaining':2})
        before=self.daily(self.get('/'))
        renamed=self.post('/course_rename',{'id':1,'name':'普通物理'})
        self.assertIn('課程名稱已更新，已自動重新排程',renamed)
        self.assertIn('普通物理／期末考',self.week(self.get('/')))
        self.assertEqual(before,self.daily(self.get('/')))
        self.assertIn('name="remaining" type="number" value="2.0"',self.get('/progress'))

    def test_course_deletion_requires_confirmation_and_recalculates(self):
        self.post('/course',{'name':'另一課程'})
        self.save('待刪任務',3,3)
        self.save('保留任務',4,3,course_id=2)
        confirm=self.get('/tasks?delete_course=1')
        self.assertIn('確認刪除：物理',confirm)
        self.assertIn('1 項任務',confirm)
        self.assertIn('name="expected_task_ids" value="1"',confirm)
        self.assertEqual(sum(self.daily(self.get('/'))),7)
        payload={'id':1,'expected_name':'物理','expected_task_ids':'1'}
        status,_,body=self.request('POST','/course_delete',payload)
        self.assertEqual(status,400)
        self.assertIn('請先確認刪除',body)
        self.assertEqual(sum(self.daily(self.get('/'))),7)
        deleted=self.post('/course_delete',{**payload,'confirm':'1'})
        self.assertIn('課程及其所屬任務已刪除，已自動重新排程',deleted)
        self.assertNotIn('待刪任務',deleted)
        self.assertIn('另一課程／保留任務',self.week(self.get('/')))
        self.assertEqual(sum(self.daily(self.get('/'))),4)
        self.assertNotIn('待刪任務',self.get('/progress'))

    def test_empty_course_deletion_and_duplicate_name(self):
        self.post('/course',{'name':'暫存'})
        status,_,body=self.request('POST','/course_rename',{'id':2,'name':'物理'})
        self.assertEqual(status,400)
        self.assertIn('課程名稱已存在',body)
        confirm=self.get('/tasks?delete_course=2')
        self.assertIn('0 項任務',confirm)
        result=self.post('/course_delete',{'id':2,'expected_name':'暫存','expected_task_ids':'','confirm':'1'})
        self.assertNotIn('暫存',result)
        result=self.post('/course_delete',{'id':1,'expected_name':'物理','expected_task_ids':'','confirm':'1'})
        self.assertIn('目前沒有課程',result)
        self.assertIn('請先新增課程，再新增任務',result)

    def test_stale_course_confirmation_keeps_new_tasks(self):
        self.save('原任務',2,3)
        self.get('/tasks?delete_course=1')
        self.save('後新增任務',2,3)
        status,_,body=self.request('POST','/course_delete',{
            'id':1,'expected_name':'物理','expected_task_ids':'1','confirm':'1'})
        self.assertEqual(status,400)
        self.assertIn('請重新確認刪除',body)
        self.assertEqual(sum(self.daily(self.get('/'))),4)

    def test_policy_is_required_for_new_groups_and_major_exam_is_fixed(self):
        task={'id':'','course_id':1,'name':'新類型','due':self.today.isoformat(),
              'importance':'3','hours':4,'kind':'short_task'}
        status,_,body=self.request('POST','/save',task)
        self.assertEqual(status,400)
        self.assertIn('請選擇截止後是否允許補救',body)
        flexible=self.post('/save',{**task,'hard_deadline':'0'})
        self.assertIn('可補救',flexible)
        fixed=self.save('固定大考',4,0,kind='major_exam',hard_deadline='0')
        self.assertIn('固定大考',fixed)
        edit=self.get('/tasks?edit=2')
        self.assertIn('value="1" selected>固定截止',edit)
        status,_,body=self.request('POST','/save',{**task,'kind':'course_task','hard_deadline':'1',
            'recovery':(self.today+timedelta(days=1)).isoformat()})
        self.assertEqual(status,400)
        self.assertIn('固定截止任務不適用補救期限',body)

    def test_invalid_save_no_success_notice_or_changed_plan(self):
        self.save('正常作業', 3, 3)
        status, _, body = self.request('POST', '/save', {
            'id': '', 'course_id': 1, 'name': '無效作業',
            'due': self.today.isoformat(), 'importance': '3', 'hours': -1})
        self.assertEqual(status, 400)
        self.assertNotIn('已自動重新排程', body)
        self.assertIn('工時須為非負有限數值', body)
        self.assertEqual(sum(self.daily(self.get('/'))), 3)

    def assert_no_overview(self, html):
        for marker in ('<h2>期限及資料提醒</h2>', '<h2>未來七天建議排程</h2>',
                       'id="schedule-warnings"', 'id="weekly"'):
            self.assertNotIn(marker, html)

    def test_overview_sections_only_on_home(self):
        self.save('未填工時', '', 3)
        home=self.get('/')
        for marker in ('<h2>期限及資料提醒</h2>', '<h2>未來七天建議排程</h2>',
                       'id="schedule-warnings"', 'id="weekly"'):
            self.assertEqual(home.count(marker), 1)
        self.assertIn('未填剩餘工時：物理／未填工時', home)
        for route in ('/tasks', '/tasks?edit=1', '/tasks?delete_course=1',
                      '/progress', '/time', '/tasks?updated=save', '/progress?updated=preferences'):
            with self.subTest(route=route):
                self.assert_no_overview(self.get(route))

    def test_combined_progress_and_preferences(self):
        self.save('待辦', 6, 3)
        page=self.get('/progress')
        nav=page.split('<nav>',1)[1].split('</nav>',1)[0]
        self.assertEqual(re.findall(r'href="([^"]+)"', nav), ['/', '/tasks', '/progress'])
        self.assertIn('學習進度／偏好設定', nav)
        self.assertIn('<h2>學習進度</h2>', page)
        self.assertIn('<h2>排程偏好</h2>', page)
        self.assertLess(page.index('<h2>學習進度</h2>'),page.index('<h2>排程偏好</h2>'))
        self.assertIn('action="/progress"', page)
        self.assertIn('action="/preferences"', page)
        self.assertNotIn('不填每日上限即可自動推算', page)
        self.assertNotIn('舊版逐日容量不再使用', page)
        self.assertEqual(page, self.get('/time'))
        self.assert_no_overview(page)

    def test_preferences_save_and_validation_on_combined_page(self):
        self.save('待辦', 6, 3)
        status, location, _=self.request('POST','/preferences',
            {'limit':1,'buffer':0,'session':45,'rest0':1})
        self.assertEqual(status,303)
        self.assertEqual(location,'/progress?updated=preferences')
        saved=self.get(location)
        self.assertIn('排程偏好已儲存，已自動重新排程',saved)
        self.assertIn('name="limit" type="number" value="1.0"',saved)
        self.assertIn('name="rest0" value="1" checked',saved)
        self.assertIn('value="45" selected',saved)
        self.assertIn('<h2>學習進度</h2>',saved)
        self.assert_no_overview(saved)
        homepage=self.get('/')
        for i,h in enumerate(self.daily(homepage)):
            self.assertLessEqual(h,1)
            if (self.today+timedelta(days=i)).weekday()==0:
                self.assertEqual(h,0)
        status, _, error=self.request('POST','/preferences',{'limit':25,'buffer':0,'session':45})
        self.assertEqual(status,400)
        self.assertIn('role="alert"',error)
        self.assertIn('<h2>學習進度</h2>',error)
        self.assertIn('<h2>排程偏好</h2>',error)
        self.assertIn('name="limit" type="number" value="1.0"',error)
        self.assert_no_overview(error)
        self.assertEqual(self.daily(homepage),self.daily(self.get('/')))

    def test_success_notice_links_to_home_sections(self):
        result=self.save('未知工時', '', 3)
        self.assert_no_overview(result)
        self.assertIn('href="/#schedule-warnings"',result)
        self.assertIn('href="/#weekly"',result)
        self.assertNotIn('href="#schedule-warnings"',result)
        self.assertNotIn('href="#weekly"',result)
        self.assertIn('id="schedule-warnings"',self.get('/'))
        self.assertIn('id="weekly"',self.get('/'))

if __name__ == '__main__':
    unittest.main(verbosity=2)
