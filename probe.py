"""轻量探测：只用 requests 直连东财，判断今日数据是否已经变化。

为什么需要它：GitHub Actions 每次触发都要先 pip install akshare（约 30~60 秒）才能开始抓数。
有了这个探测，数据没变的轮次只需 2 个 HTTP 请求、几秒钟就能结束，
后续「装依赖 / 完整抓席位 / 提交 / 部署」全部跳过，于是可以放心地高频触发。

输出到 GITHUB_OUTPUT：
  changed=false -> 数据没变，跳过整个构建与部署
  changed=true  -> 数据变了（或探测异常），继续走完整流程
异常一律保守输出 changed=true，绝不卡死更新。
"""
import datetime as dt, json, os, re
import requests

LHB_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
ZT_URL = "https://push2ex.eastmoney.com/getTopicZTPool"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def is_st(name):
    s = str(name).replace(" ", "").replace("\u3000", "").upper()
    return bool(re.match(r"^(?:\*?ST|S\*?ST)", s))


def lhb_csv(day):
    """与 fetch.py 完全一致的龙虎榜 csv；当天没有数据返回 None。"""
    d = day.strftime("%Y-%m-%d")
    params = {
        "sortColumns": "SECURITY_CODE,TRADE_DATE",
        "sortTypes": "1,-1",
        "pageSize": "5000",
        "pageNumber": "1",
        "reportName": "RPT_DAILYBILLBOARD_DETAILSNEW",
        "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,TRADE_DATE,CHANGE_RATE,"
                   "BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT",
        "source": "WEB",
        "client": "WEB",
        "filter": "(TRADE_DATE<='%s')(TRADE_DATE>='%s')" % (d, d),
    }
    seen, rows, page = set(), [], 1
    while True:
        params["pageNumber"] = str(page)
        res = requests.get(LHB_URL, params=params, headers=HEADERS, timeout=25).json().get("result") or {}
        for r in (res.get("data") or []):
            code = str(r["SECURITY_CODE"])
            if code in seen:  # 与 fetch.py 的 drop_duplicates(subset="代码") 一致：保留首次出现
                continue
            seen.add(code)
            name = str(r["SECURITY_NAME_ABBR"]).replace(",", "")
            if is_st(name):
                continue
            rows.append((name, float(r["BILLBOARD_BUY_AMT"]) / 1e4, float(r["BILLBOARD_SELL_AMT"]) / 1e4))
        if page >= int(res.get("pages") or 1):
            break
        page += 1
    if not rows:
        return None
    return "\n".join("%s,%.0f,%.0f" % (n, b, s) for n, b, s in rows)


def zt_list(day):
    """与 fetch.py 完全一致的涨停池列表：[名称, 首次封板时间(HHMMSS), 连板数]。"""
    params = {
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "dpt": "wz.ztzt",
        "Pageindex": "0",
        "pagesize": "10000",
        "sort": "fbt:asc",
        "date": day.strftime("%Y%m%d"),
    }
    pool = ((requests.get(ZT_URL, params=params, headers=HEADERS, timeout=25).json().get("data") or {}).get("pool")) or []
    out = []
    for r in pool:
        name = str(r["n"]).replace(",", "")
        if is_st(name):
            continue
        try:
            boards = int(r["lbc"])
        except Exception:
            boards = 1
        out.append([name, str(r["fbt"]).zfill(6)[:6], boards])
    out.sort(key=lambda x: x[1])
    return out


def prev():
    try:
        t = open("data.js", encoding="utf-8").read()
        d = re.search(r'LHB_DATE="([^"]+)"', t).group(1)
        v = json.loads(re.search(r'LHB_DATA=("(?:\\.|[^"\\])*")', t).group(1))
        z = json.loads(re.search(r'LHB_ZT=(\[.*?\]);', t, re.S).group(1))
        return d, v, z
    except Exception:
        return "", "", []


def emit(changed):
    msg = "changed=true" if changed else "changed=false"
    print("探测结果：" + msg)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(msg + "\n")


def main():
    try:
        pdate, pcsv, pzt = prev()
        # GitHub Actions 是 UTC 时区，必须换算成北京时间，否则北京 00:00–08:00
        # 期间会拿到前一天的日期，探测结果全错。
        day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        csv = lhb_csv(day)
        zt = zt_list(day)
        if csv is None:
            # 今天东财还没出数据。仓库里已有数据就等下一轮（changed=false，
            # 整条流水线跳过，避免白跑一次构建部署）；仓库为空才需要首次构建。
            # 注意：绝不能在这里输出 true —— fetch.py 往前找交易日后会判定
            # 「数据未变化」直接退出，但工作流仍会继续部署旧数据，白白浪费一轮。
            emit(not bool(pcsv))
            return
        same = (pdate == day.isoformat() and pcsv == csv)
        if zt:  # 涨停池拿到数据才参与比较，避免接口偶发为空导致反复重跑
            same = same and (pzt == zt)
        emit(not same)
    except Exception as e:
        print("探测异常，保守继续完整更新：%r" % (e,))
        emit(True)


main()
