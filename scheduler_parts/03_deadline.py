from datetime import date

try:
    due = date.fromisoformat(input('截止日期（YYYY-MM-DD）：'))
    days = (due - date.today()).days
    if days < 0:
        print(f'已逾期 {-days} 天')
    elif days == 0:
        print('今天截止')
    else:
        print(f'距離截止日期還有 {days} 天')
except ValueError:
    print('日期格式錯誤，或日期不存在。')
