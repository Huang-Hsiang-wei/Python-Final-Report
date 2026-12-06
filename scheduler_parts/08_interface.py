from datetime import date
import math

# 不依賴其他模組的文字介面，可直接在 Colab 執行
records = []
while True:
    print('\n1. 新增任務  2. 顯示任務  3. 離開')
    choice = input('請選擇：')
    if choice == '1':
        try:
            course = input('課程：').strip()
            name = input('任務：').strip()
            due = date.fromisoformat(input('截止日期（YYYY-MM-DD）：'))
            importance = int(input('重要程度（1～5）：'))
            hours = float(input('預估工時：'))
            if not course or not name or not 1 <= importance <= 5 or not math.isfinite(hours) or hours < 0:
                raise ValueError
            records.append([course, name, due.isoformat(), importance, hours])
            print('新增成功')
        except ValueError:
            print('資料格式錯誤，請重新輸入。')
    elif choice == '2':
        if not records:
            print('目前沒有任務')
        for task in records:
            print(*task, sep='｜')
    elif choice == '3':
        break
    else:
        print('請輸入 1、2 或 3。')
