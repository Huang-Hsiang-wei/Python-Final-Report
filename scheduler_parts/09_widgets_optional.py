# 選用：Colab 圖形操作介面，需安裝 ipywidgets
import ipywidgets as widgets
from IPython.display import display, clear_output
from datetime import date

records = []
course = widgets.Text(description='課程')
name = widgets.Text(description='任務')
due = widgets.DatePicker(description='截止日期', value=date.today())
importance = widgets.IntSlider(description='重要程度', min=1, max=5, value=3)
hours = widgets.FloatText(description='工時', value=1)
button = widgets.Button(description='新增任務')
output = widgets.Output()

def add_task(event):
    with output:
        clear_output(wait=True)
        if not course.value.strip() or not name.value.strip() or due.value is None or not 0 <= hours.value < float('inf'):
            print('請完整輸入資料，工時必須是非負有限數字。')
            return
        records.append((course.value, name.value, due.value, importance.value, hours.value))
        for c, n, d, i, h in records:
            print(f'{c}｜{n}｜{d}｜重要程度 {i}｜{h:g} 小時')

button.on_click(add_task)
display(widgets.VBox([course, name, due, importance, hours, button, output]))
