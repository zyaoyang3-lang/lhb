import datetime as dt, json, time
import akshare as ak

def get(day):
    d = day.strftime("%Y%m%d")
    try:
        df = ak.stock_lhb_detail_em(start_date=d, end_date=d)
    except Exception:
        return None
    return df if df is not None and len(df) else None

day, df = dt.date.today(), None
for _ in range(8):  # 今天没数据就往前找最近一个交易日
    df = get(day)
    if df is not None:
        break
    day -= dt.timedelta(days=1)
if df is None:
    raise SystemExit("没有取到龙虎榜数据，请稍后重试")

df = df.drop_duplicates(subset="代码")
rows = []
for _, r in df.iterrows():
    buy = float(r["龙虎榜买入额"]) / 1e4   # 元 -> 万元
    sell = float(r["龙虎榜卖出额"]) / 1e4
    rows.append((str(r["名称"]).replace(",", ""), str(r["代码"]), buy, sell))

# 只取净买入前15、净卖出前15 的席位明细（买卖各前五）
rows_sorted = sorted(rows, key=lambda x: x[2] - x[3], reverse=True)
pick = [x for x in rows_sorted if x[2] - x[3] > 0][:15] + [x for x in rows_sorted if x[2] - x[3] < 0][-15:]
d = day.strftime("%Y%m%d")
seats = {}
for i, (name, code, _, _) in enumerate(pick, 1):
    item = {}
    for flag, key in (("买入", "buy"), ("卖出", "sell")):
        try:
            t = ak.stock_lhb_stock_detail_em(symbol=code, date=d, flag=flag).fillna(0)
            item[key] = [[str(a["交易营业部名称"]), float(a["买入金额"]) / 1e4, float(a["卖出金额"]) / 1e4]
                         for _, a in t.iterrows()]
        except Exception:
            item[key] = []
        time.sleep(0.3)
    seats[name] = item
    print("席位明细 %d/%d  %s" % (i, len(pick), name))

csv = "\n".join("%s,%.0f,%.0f" % (n, b, s) for n, _, b, s in rows)
with open("data.js", "w", encoding="utf-8") as f:
    f.write('window.LHB_DATE="%s";\nwindow.LHB_DATA=%s;\nwindow.LHB_SEATS=%s;\n' % (
        day.isoformat(), json.dumps(csv, ensure_ascii=False), json.dumps(seats, ensure_ascii=False)))
print("完成：%s，共 %d 只" % (day, len(rows)))
