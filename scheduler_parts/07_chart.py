import matplotlib.pyplot as plt

# 獨立測試資料：各日截止任務工時與可用時間
labels = ['Day 1', 'Day 2', 'Day 3', 'Day 4', 'Day 5', 'Day 6', 'Day 7']
demand = [0, 8, 0, 9, 0, 4, 0]
capacity = [2, 2, 2, 2, 2, 2, 2]
x = list(range(7))
plt.bar([i - 0.2 for i in x], demand, width=0.4, label='Due workload')
plt.bar([i + 0.2 for i in x], capacity, width=0.4, label='Available time')
plt.xticks(x, labels)
plt.ylabel('Hours')
plt.title('7-day study workload')
plt.legend()
plt.tight_layout()
plt.savefig("workload_demo.png", dpi=150)
plt.show()
