import datetime as dt, json, os, time
import akshare as ak

# 游资名单：[名称, [关键词组, ...]]。同一组关键词需同时出现在营业部名称里。可自行增删。
HY = [
 ["章盟主", [["国泰","上海","江苏路"],["国泰","宁波","彩虹北路"],["中信证券","杭州","延安路"],["中信证券","杭州","富春路"],["中泰","上海","建国中路"]]],
 ["炒股养家", [["中信证券","溧阳路"],["中信证券","古北路"],["光大","杭州","庆春路"],["华鑫","宛平南路"],["华鑫","宁波","沧海路"],["华鑫","红谷中大道"]]],
 ["赵老哥", [["银河","绍兴"],["浙商","绍兴"]]],
 ["乔帮主", [["招商","蛇口工业"]]],
 ["方新侠", [["兴业","陕西"]]],
 ["作手新一", [["国泰","南京","太平南路"],["国泰","武汉","紫阳东路"]]],
 ["桑田路", [["宁波","桑田路"]]],
]

def hy_of(seat):
    for name, groups in HY:
        for ks in groups:
            if all(k in seat for k in ks):
                return name
    return ""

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

why = {}
if "上榜原因" in df.columns:
    for c, w in zip(df["代码"], df["上榜原因"]):
        if str(w) not in why.setdefault(c, []):
            why[c].append(str(w))
df = df.drop_duplicates(subset="代码")
rows, meta = [], {}
for _, r in df.iterrows():
    name = str(r["名称"]).replace(",", "")
    buy, sell = float(r["龙虎榜买入额"]) / 1e4, float(r["龙虎榜卖出额"]) / 1e4  # 元 -> 万元
    try:
        pct = round(float(r["涨跌幅"]), 2)
    except Exception:
        pct = None
    rows.append((name, str(r["代码"]), buy, sell))
    meta[name] = {"p": pct, "w": "；".join(why.get(r["代码"], []))}

d = day.strftime("%Y%m%d")
def seat(code, flag):
    for _ in range(2):  # 失败重试一次
        try:
            t = ak.stock_lhb_stock_detail_em(symbol=code, date=d, flag=flag).fillna(0)
            return [[str(a["交易营业部名称"]), float(a["买入金额"]) / 1e4, float(a["卖出金额"]) / 1e4]
                    for _, a in t.iterrows()]
        except Exception:
            time.sleep(1)
    return []

seats = {}
for i, (name, code, _, _) in enumerate(rows, 1):
    seats[name] = {"buy": seat(code, "买入"), "sell": seat(code, "卖出")}
    time.sleep(0.5)
    print("席位明细 %d/%d  %s" % (i, len(rows), name))

# ---- 历史记录（最近 30 个交易日）----
hist = []
if os.path.exists("history.js"):
    try:
        hist = json.loads(open("history.js", encoding="utf-8").read().split("=", 1)[1].strip().rstrip(";"))
    except Exception:
        hist = []
hist = [h for h in hist if h["d"] != day.isoformat()]
if len(hist) < 3:  # 首次运行：补上最近几天的上榜记录（只含股票，不含游资）
    try:
        t = ak.stock_lhb_detail_em(start_date=(day - dt.timedelta(days=21)).strftime("%Y%m%d"), end_date=d)
        t = t.drop_duplicates(subset=["上榜日", "代码"])
        bf = {}
        for _, r in t.iterrows():
            bf.setdefault(str(r["上榜日"])[:10], {})[str(r["名称"]).replace(",", "")] = \
                round((float(r["龙虎榜买入额"]) - float(r["龙虎榜卖出额"])) / 1e4)
        have = {h["d"] for h in hist}
        hist += [{"d": k, "s": v, "h": {}} for k, v in bf.items() if k not in have and k != day.isoformat()]
    except Exception:
        pass
h = {}
for stock, sd in seats.items():
    seen = set()
    for k in ("buy", "sell"):
        for s_, b, s in sd[k]:
            if s_ in seen:
                continue
            seen.add(s_)
            g = hy_of(s_)
            if g:
                h.setdefault(g, {})
                h[g][stock] = round(h[g].get(stock, 0) + b - s)
hist.append({"d": day.isoformat(), "s": {n: round(b - s) for n, _, b, s in rows}, "h": h})
hist = sorted(hist, key=lambda x: x["d"])[-30:]
dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
with open("history.js", "w", encoding="utf-8") as f:
    f.write("window.LHB_HIST=%s;\n" % dump(hist))

csv = "\n".join("%s,%.0f,%.0f" % (n, b, s) for n, _, b, s in rows)
with open("data.js", "w", encoding="utf-8") as f:
    f.write('window.LHB_DATE="%s";\nwindow.LHB_DATA=%s;\nwindow.LHB_SEATS=%s;\nwindow.LHB_META=%s;\nwindow.LHB_HY=%s;\n' % (
        day.isoformat(), dump(csv), dump(seats), dump(meta), dump(HY)))
print("完成：%s，共 %d 只，历史 %d 天" % (day, len(rows), len(hist)))
