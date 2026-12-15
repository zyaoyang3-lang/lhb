import datetime as dt, json, os, random, re, time
from concurrent.futures import ThreadPoolExecutor
import akshare as ak

# 游资名单：[名称, [关键词组, ...]]。同一组关键词需同时出现在营业部名称里。可自行增删。
# 增删游资时请同步修改 index.html 里的 DEFAULT_HY 与 STYLE，两处名单需保持一致。
HY = [
 ["章盟主", [["国泰","上海","江苏路"],["国泰","宁波","彩虹北路"],["中信证券","杭州","延安路"],["中信证券","杭州","富春路"],["中泰","上海","建国中路"]]],
 ["炒股养家", [["中信证券","溧阳路"],["中信证券","古北路"],["光大","杭州","庆春路"],["华鑫","宛平南路"],["华鑫","宁波","沧海路"],["华鑫","红谷中大道"]]],
 ["赵老哥", [["银河","绍兴"],["浙商","绍兴"]]],
 ["乔帮主", [["招商","蛇口工业"]]],
 ["方新侠", [["兴业","陕西"]]],
 ["作手新一", [["国泰","南京","太平南路"],["国泰","武汉","紫阳东路"]]],
 ["桑田路", [["宁波","桑田路"]]],
 ["陈小群", [["银河","大连","黄河路"],["银河","大连","金马路"],["银河","北京","中关村"],["东亚前海","苏州","留园路"]]],
 ["上塘路", [["财通","杭州","上塘路"],["财通","杭州","体育馆"]]],
 ["中山东路", [["国泰","中山东路"]]],
 ["佛山系", [["光大","佛山","绿景"],["光大","佛山","季华"],["湘财","佛山","祖庙"],["长江","佛山","普澜"]]],
 ["小鳄鱼", [["南京证券","大钟亭"],["中金财富","南京","太平南路"],["中投","南京","太平南路"],["华泰","上海","武定路"],["东方证券","源深路"]]],
 ["欢乐海岸", [["中泰","深圳","欢乐海岸"],["华泰","益田路","荣超"],["中信证券","深圳分公司"]]],
 ["余哥", [["东吴","苏州","相城大道"],["财通","普陀山"],["申港","湖北分公司"],["申港","江苏分公司"],["甬兴","四川分公司"]]],
 ["呼家楼", [["中信","北京","呼家楼"],["中信建投","中信大厦"],["中信","上海","凯滨路"]]],
 ["92科比", [["国泰","泰州","鼓楼南路"],["兴业","南京","天元东路"]]],
 ["六一中路", [["招商","福州","六一中路"]]],
 ["上海超短帮", [["国泰","上海","新闸路"]]],
 ["深南哥", [["光大","深圳","金田路"],["申万","深圳","金田路"]]],
 ["著名刺客", [["海通","北京","阜外"],["东莞证券","北京分公司"]]],
 ["北京炒家", [["长城","绵阳","飞云大道"]]],
 ["消闲派", [["国泰","宜昌","沿江大道"],["开源","西安","西大街"]]],
 ["宁波解放南", [["光大","宁波","解放南"]]],
 ["北京知春路", [["国泰","北京","知春路"]]],
]

def hy_of(seat):
    for name, groups in HY:
        for ks in groups:
            if all(k in seat for k in ks):
                return name
    return ""

def is_st(name):
    # ST / *ST / SST / S*ST 等风险警示股，一律剔除
    s = str(name).replace(" ", "").replace("\u3000", "").upper()
    return bool(re.match(r"^(?:\*?ST|S\*?ST)", s))

def zt_pool(day):
    # 涨停最快：当日收盘涨停股池，剔除 ST，按首次封板时间升序
    # 返回 [[名称, 首次封板时间(HHMMSS), 连板数], ...]
    try:
        t = ak.stock_zt_pool_em(date=day.strftime("%Y%m%d"))
    except Exception:
        return []
    if t is None or not len(t):
        return []
    out = []
    for _, r in t.iterrows():
        name = str(r["名称"]).replace(",", "")
        if is_st(name):
            continue
        t0 = str(r["首次封板时间"]).strip().zfill(6)[:6]
        try:
            boards = int(r["连板数"])
        except Exception:
            boards = 1
        out.append([name, t0, boards])
    out.sort(key=lambda x: x[1])
    return out

def get(day):
    d = day.strftime("%Y%m%d")
    try:
        df = ak.stock_lhb_detail_em(start_date=d, end_date=d)
    except Exception:
        return None
    return df if df is not None and len(df) else None

# 注意：GitHub Actions 跑在 UTC 时区，dt.date.today() 会比北京慢 8 小时。
# 北京 00:00–08:00 期间 UTC 还在前一天，会导致取错日期。
# 这里显式换算成北京时间（A 股交易日以北京时间为准）。
_BJ = dt.timezone(dt.timedelta(hours=8))
day, df = dt.datetime.now(_BJ).date(), None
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
    if is_st(name):
        continue
    buy, sell = float(r["龙虎榜买入额"]) / 1e4, float(r["龙虎榜卖出额"]) / 1e4  # 元 -> 万元
    try:
        pct = round(float(r["涨跌幅"]), 2)
    except Exception:
        pct = None
    rows.append((name, str(r["代码"]), buy, sell))
    meta[name] = {"p": pct, "w": "；".join(why.get(r["代码"], []))}

csv = "\n".join("%s,%.0f,%.0f" % (n, b, s) for n, _, b, s in rows)
zt = zt_pool(day)

# 幂等：与仓库里已同步的数据完全一致时直接退出。
# 高频轮询下，数据没更新的轮次几乎秒退，不做席位抓取、不提交、不重复部署。
def prev():
    try:
        t = open("data.js", encoding="utf-8").read()
        d = re.search(r'LHB_DATE="([^"]+)"', t).group(1)
        v = json.loads(re.search(r'LHB_DATA=("(?:\\.|[^"\\])*")', t).group(1))
        z = json.loads(re.search(r'LHB_ZT=(\[.*?\]);', t, re.S).group(1))
        return d, v, z
    except Exception:
        return "", "", []
pdate, pcsv, pzt = prev()
same = (pdate == day.isoformat() and pcsv == csv)
if zt:  # 涨停池拿到数据才参与比较；拿不到时保留旧数据，避免因空列表反复重跑
    same = same and (pzt == zt)
# 关键：历史里缺当天完整记录时，即使 data.js 没变也要继续，把当天补进 history，
# 否则日期切换会少一天（data.js 与 history.js 不同步）。
if same:
    try:
        _hist = json.loads(open("history.js", encoding="utf-8").read().split("=", 1)[1].strip().rstrip(";"))
        if not any(h.get("d") == day.isoformat() and h.get("r") for h in _hist):
            same = False
    except Exception:
        same = False
if same:
    print("数据未变化，跳过本轮更新")
    raise SystemExit(0)
zt_out = zt if zt else pzt

d = day.strftime("%Y%m%d")
def seat(code, flag):
    time.sleep(random.uniform(0, 0.15))  # 轻微错峰，避免并发请求同时打接口
    for _ in range(2):  # 失败重试一次
        try:
            t = ak.stock_lhb_stock_detail_em(symbol=code, date=d, flag=flag).fillna(0)
            return [[str(a["交易营业部名称"]), float(a["买入金额"]) / 1e4, float(a["卖出金额"]) / 1e4]
                    for _, a in t.iterrows()]
        except Exception:
            time.sleep(1)
    return []

def one(item):
    name, code = item
    return name, {"buy": seat(code, "买入"), "sell": seat(code, "卖出")}

# 席位明细并发抓取（原来逐只 + 每只 0.5s 等待，几十只股票要拖好几分钟）
seats = {}
with ThreadPoolExecutor(max_workers=5) as ex:
    for i, (name, sd) in enumerate(ex.map(one, [(n, c) for n, c, _, _ in rows]), 1):
        seats[name] = sd
        print("席位明细 %d/%d  %s" % (i, len(rows), name))

# 席位大面积抓取失败（接口限流/网络问题）时宁可整轮失败重试，
# 也不要发布一个「游资板块全空」的页面覆盖掉正常数据。
ok = sum(1 for sd in seats.values() if sd["buy"] or sd["sell"])
if rows and ok < len(rows) * 0.6:
    raise SystemExit("席位明细抓取失败过多（%d/%d 成功），本轮放弃，等待下次重试" % (ok, len(rows)))
print("席位明细成功 %d/%d" % (ok, len(rows)))

# ---- 历史记录（最近 60 个交易日，含完整买入/卖出/涨跌幅/上榜原因/涨停）----
# 结构：{"d":日期, "r":[[名称,买入万,卖出万,涨跌幅,上榜原因],...], "z":[[名称,封板时间,连板数],...], "h":{游资:{股票:净额}}}
# 兼容旧的 {"d","s","h"} 结构：读取时把 s（只有净额）转成 r（买入卖出缺失用 0），前端按有无 r 分支处理。
KEEP_DAYS = 60
hist = []
if os.path.exists("history.js"):
    try:
        hist = json.loads(open("history.js", encoding="utf-8").read().split("=", 1)[1].strip().rstrip(";"))
    except Exception:
        hist = []
hist = [h for h in hist if h["d"] != day.isoformat()]

# 首次运行或历史不足：用区间查询回填最近 KEEP_DAYS 个交易日的完整数据
have = {h["d"] for h in hist if h.get("r")}
if len(have) < KEEP_DAYS - 3:
    try:
        t = ak.stock_lhb_detail_em(
            start_date=(day - dt.timedelta(days=110)).strftime("%Y%m%d"), end_date=d)
        t = t.drop_duplicates(subset=["上榜日", "代码"])
        bf = {}
        for _, r0 in t.iterrows():
            nm = str(r0["名称"]).replace(",", "")
            if is_st(nm):
                continue
            dayk = str(r0["上榜日"])[:10]
            try:
                pct = round(float(r0["涨跌幅"]), 2)
            except Exception:
                pct = None
            why = str(r0["上榜原因"]).replace(",", "，") if "上榜原因" in t.columns else ""
            row = [nm, round(float(r0["龙虎榜买入额"]) / 1e4),
                   round(float(r0["龙虎榜卖出额"]) / 1e4), pct, why]
            bf.setdefault(dayk, {})[nm] = row  # 同日同名取一条（原因可能多条，够用）
        for k, rows2 in bf.items():
            if k in have or k == day.isoformat():
                continue
            hist.append({"d": k, "r": list(rows2.values()), "z": [], "h": {}, "hd": {}, "sd": {}})
    except Exception as e:
        print("回填历史失败（不影响当日）：%r" % (e,))

# 当日游资净额 + 同时买卖（做T）标记
# 注意：同一营业部可能同时出现在买入榜与卖出榜（同一行数据重复），
# 按 (席位, 买额, 卖额) 去重后再累加，避免净额翻倍。
# 分别累加游资在买入榜、卖出榜的净额：两边都出现即为「做T」
h = {}
hd = {}
for stock, sd in seats.items():
    side = {"buy": {}, "sell": {}}
    side_seen = {"buy": set(), "sell": set()}
    seen = set()
    agg = {}
    for k in ("buy", "sell"):
        for s_, b, s in sd[k]:
            g = hy_of(s_)
            if not g:
                continue
            t = (s_, round(b, 4), round(s, 4))
            if t not in side_seen[k]:
                side_seen[k].add(t)
                side[k][g] = side[k].get(g, 0) + (b - s)
            if t not in seen:
                seen.add(t)
                a = agg.setdefault(g, [0.0, 0.0])
                a[0] += b
                a[1] += s
    for g, (b, s) in agg.items():
        h.setdefault(g, {})[stock] = round(b - s)
        bs = side["buy"].get(g, 0)
        ss = side["sell"].get(g, 0)
        if bs > 0 and ss < 0:
            hd.setdefault(g, {})[stock] = [round(bs), round(ss)]

# 当日涨停池：zt 已在上方计算（zt_out 为最终采用值）
today_row = [[n, round(b), round(s)] for n, _, b, s in rows]
# 用带涨跌幅/原因的完整行覆盖（meta 里有 pct 和 w）
meta_rows = []
for n, _, b, s in rows:
    m = meta.get(n, {})
    meta_rows.append([n, round(b), round(s), m.get("p"), (m.get("w") or "").replace(",", "，")])
hist.append({"d": day.isoformat(), "r": meta_rows, "z": zt_out, "h": h, "hd": hd, "sd": seats})
hist = sorted(hist, key=lambda x: x["d"])[-KEEP_DAYS:]
# 过滤掉缺少 r 的旧结构残留（无法还原汇总/表格，避免前端显示错乱）
hist = [x for x in hist if x.get("r")]
dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
with open("history.js", "w", encoding="utf-8") as f:
    f.write("window.LHB_HIST=%s;\n" % dump(hist))

with open("data.js", "w", encoding="utf-8") as f:
    f.write('window.LHB_DATE="%s";\nwindow.LHB_DATA=%s;\nwindow.LHB_SEATS=%s;\nwindow.LHB_META=%s;\nwindow.LHB_HY=%s;\nwindow.LHB_ZT=%s;\n' % (
        day.isoformat(), dump(csv), dump(seats), dump(meta), dump(HY), dump(zt_out)))
print("完成：%s，共 %d 只，涨停 %d 只，历史 %d 天" % (day, len(rows), len(zt_out), len(hist)))
