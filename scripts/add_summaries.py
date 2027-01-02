#!/usr/bin/env python3
"""유튜브 요약 추가 도구 — 스케줄 액션이 새 요약을 사이트에 붙일 때 쓴다.

사용법
    python3 scripts/add_summaries.py new.json              # 파일에서 읽기
    python3 scripts/add_summaries.py - < new.json           # 표준입력
    python3 scripts/add_summaries.py --date 2026-11-18 new.json
    python3 scripts/add_summaries.py --dry-run new.json      # 쓰지 않고 미리보기

입력 형식 (둘 다 허용)
    1) [ {summary}, {summary}, ... ]
    2) {"date": "2026-11-18", "label": "2026년 11월 18일 수요일", "summaries": [ ... ]}

summary 필드
    videoId   (필수) 유튜브 영상 ID. 고유 키. 같은 ID는 기본적으로 건너뛴다.
    title     (필수) 영상 제목
    channel   (필수) 채널 이름
    category  영단 슬러그 — stock(증시) coin(코인) trading(트레이딩) macro(매크로)
              economy(경제) realestate(부동산) finance(재테크) tax(세금) ai(AI)
              tech(테크) politics(정치) society(사회) defense(국방) trend(트렌드)
              mind(심리) health(건강) review(리뷰) daily(일상) game(게임) 등
              (`·`으로 묶는 두 단어 라벨은 쓰지 않는다 — 영상 주제에 딱 맞는 1단어)
    categoryLabel  영상 주제에 딱 맞는 깔끔한 1단어. 비우면 category에서 자동 채움
    blocks    본문 블록 배열 — [{"type":"h|p|ul|callout","text":..,"items":[..]}]
              · flow    {"type":"flow","title":..,"steps":[{"label":..,"note":..}]}      단계·인과 흐름
              · bars    {"type":"bars","title":..,"items":[{"label":..,"value":1.5,"display":"80%","tone":"accent|red|blue|amber"}]}  수치 막대
              · compare {"type":"compare","title":..,"cols":[{"title":..,"badge":..,"points":[..]}]}  2열 비교
              · donut   {"type":"donut","title":..,"centerLabel":..,"centerValue":..,"items":[{"label":..,"value":50,"display":"50%","tone":..}]}  원형 비중
              · levels  {"type":"levels","title":..,"unit":..,"levels":[{"price":7182,"label":..,"tone":..}]}  지지/저항·가격 구간
              · timeline{"type":"timeline","title":..,"events":[{"time":..,"title":..,"note":..}]}  시간순 전개
              · stats   {"type":"stats","title":..,"items":[{"label":..,"value":..,"sub":..,"tone":..}]}  지표 타일
              · table   {"type":"table","title":..,"headers":[..],"rows":[[..],..]}             비교 표
              · svg     {"type":"svg","title":..,"caption":..,"svg":"<svg viewBox=..>..</svg>"}  자유형 도식
              (본문 p·ul·callout 을 축약하지 말고 그 아래에 걸맞은 시각화 블록을 덧붙인다)
              svg 내부 문자열은 임의 축약·손상 없이 그대로 보존한다(스크립트·이벤트
              속성·foreignObject 등은 웹페이지 app.js가 삽입 전에 걷어낸다).
    text      blocks 대신 줄글 하나로 줄 때. 아래 규칙으로 blocks로 변환된다.
                "## 제목" / "### 제목"   -> h
                "- 항목" / "* 항목"      -> ul
                "> 인용"                 -> callout
                빈 줄로 나뉜 덩어리      -> p
              (본문 안의 **굵게** 표기는 그대로 유지된다)
    publishedAt / duration / thumbnail / kind / url  선택
      publishedAt  업로드 시각. 유튜브 표기 그대로("2026-11-17T14:01:14+09:00", "...Z",
                   "2026-11-17 14:01") — 시간대가 없으면 KST로 보고, 저장은 KST ISO로 맞춘다.
      duration     영상 길이. 초(147) 또는 "2:27" / "1:12:22" 모두 받아 초로 저장한다.
      thumbnail    썸네일 주소. 비우면 https://i.ytimg.com/vi/{videoId}/hqdefault.jpg 를 채운다.
                   (화면은 maxresdefault → 넣은 주소 → mqdefault → hqdefault 순으로 시도한다)
      tldr         한 줄 요약(제목과 본문 사이, 박스 없음). 선택 필드지만 새 요약은 채운다.
                   비어 있으면 필드를 넣지 않는다(과거 글 호환 — 화면은 아무것도 안 그린다).

동작
    - data/YYYY-MM-DD.json 에 요약을 뒤에 붙이고(같은 videoId는 건너뜀),
    - data/index.json 을 data/*.json 전체를 훑어 다시 만든다.
    - 푸시는 하지 않는다. 커밋·푸시는 호출하는 쪽에서 한다.
"""

import argparse
import datetime as dt
import glob
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SHARE_DIR = os.path.join(ROOT, "s")
INDEX = os.path.join(DATA, "index.json")

CATEGORY_LABELS = {
    "stock": "증시",
    "coin": "코인",
    "trading": "트레이딩",
    "macro": "매크로",
    "economy": "경제",
    "realestate": "부동산",
    "finance": "재테크",
    "tax": "세금",
    "ai": "AI",
    "tech": "테크",
    "politics": "정치",
    "society": "사회",
    "defense": "국방",
    "trend": "트렌드",
    "mind": "심리",
    "health": "건강",
    "review": "리뷰",
    "daily": "일상",
    "game": "게임",
    "sports": "스포츠",
    "entertain": "연예",
    "life": "리뷰",
    "etc": "기타",
}
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
KST = dt.timezone(dt.timedelta(hours=9))
DEFAULT_THUMB = "https://i.ytimg.com/vi/%s/hqdefault.jpg"


def now_kst():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def iso(d):
    return d.isoformat(timespec="seconds")


def date_label(date_str):
    d = dt.date.fromisoformat(date_str)
    return "%d년 %d월 %d일 %s요일" % (d.year, d.month, d.day, WEEKDAYS[d.weekday()])


def text_to_blocks(text):
    """줄글 하나를 blocks로 바꾼다."""
    blocks = []
    buf = []

    def flush_para():
        if buf:
            blocks.append({"type": "p", "text": " ".join(x.strip() for x in buf).strip()})
            buf.clear()

    ul_items = []
    ol_items = []

    def flush_ul():
        if ul_items:
            blocks.append({"type": "ul", "items": list(ul_items)})
            ul_items.clear()

    def flush_ol():
        if ol_items:
            blocks.append({"type": "ol", "items": list(ol_items)})
            ol_items.clear()

    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        s = line.strip()
        if not s:
            flush_para()
            flush_ul()
            flush_ol()
            continue
        m = re.match(r"^#{2,4}\s+(.*)$", s)
        if m:
            flush_para()
            flush_ul()
            flush_ol()
            blocks.append({"type": "h", "text": m.group(1).strip()})
            continue
        m = re.match(r"^[-*•]\s+(.*)$", s)
        if m:
            flush_para()
            flush_ol()
            ul_items.append(m.group(1).strip())
            continue
        m = re.match(r"^\d+\.\s+(.*)$", s)
        if m:
            flush_para()
            flush_ul()
            ol_items.append(m.group(1).strip())
            continue
        m = re.match(r"^>\s?(.*)$", s)
        if m:
            flush_para()
            flush_ul()
            flush_ol()
            blocks.append({"type": "callout", "text": m.group(1).strip()})
            continue
        flush_ul()
        flush_ol()
        buf.append(s)
    flush_para()
    flush_ul()
    flush_ol()
    return blocks


VIZ_TONES = ("accent", "red", "blue", "amber", "green", "violet")
VIZ_BLOCK_TYPES = ("flow", "bars", "compare", "donut", "levels", "timeline",
                   "stats", "table", "svg")
TEXT_BLOCK_TYPES = ("h", "p", "ul", "ol", "callout")
ALL_BLOCK_TYPES = TEXT_BLOCK_TYPES + VIZ_BLOCK_TYPES


def _s(v):
    return str(v if v is not None else "").strip()


def _tone(v):
    t = _s(v).lower()
    return t if t in VIZ_TONES else ""


def _num(v):
    """숫자로 읽히는 값만 float/int로. 그 밖의 표기는 임의 보정 없이 버린다."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def _value(v):
    """value 계열 필드: 숫자면 숫자로, 아니면 표기 그대로(문자열) 살린다."""
    if v is None or _s(v) == "":
        return None
    n = _num(v)
    return n if n is not None else _s(v)


def norm_published(v):
    """업로드 시각을 KST ISO 문자열로 맞춘다. 알아볼 수 없는 표기는 그대로 돌려준다."""
    if not v:
        return None
    raw = str(v).strip()
    if not raw:
        return None
    txt = raw.replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(txt)
    except ValueError:
        d = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                d = dt.datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if d is None:
            return raw
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d.astimezone(KST).isoformat(timespec="seconds")


def norm_duration(v):
    """영상 길이를 초 단위 정수로. 147 / \"2:27\" / \"1:12:22\" 모두 받는다."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v)) if v > 0 else None
    t = str(v).strip()
    if not t:
        return None
    if re.fullmatch(r"\d+", t):
        return int(t) or None
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,3}):(\d{2})", t)
    if m:
        sec = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        return sec or None
    return None


def normalize(item, date_str, stamp, replacing=False):
    vid = (item.get("videoId") or item.get("id") or "").strip()
    if not vid:
        raise ValueError("videoId가 없는 요약: %r" % item.get("title"))
    s = {
        "id": vid,
        "videoId": vid,
        "url": item.get("url") or "https://www.youtube.com/watch?v=" + vid,
        "channel": (item.get("channel") or "").strip(),
        "category": (item.get("category") or "etc").strip(),
        "categoryLabel": (item.get("categoryLabel") or "").strip()
        or CATEGORY_LABELS.get((item.get("category") or "etc").strip(), "기타"),
        "title": (item.get("title") or "").strip(),
    }
    published = norm_published(item.get("publishedAt"))
    if published:
        s["publishedAt"] = published
    duration = norm_duration(item.get("duration"))
    if duration:
        s["duration"] = duration
    s["thumbnail"] = (item.get("thumbnail") or "").strip() or (DEFAULT_THUMB % vid)
    s["addedAt"] = item.get("addedAt") or stamp
    tldr = _s(item.get("tldr"))
    if tldr:
        s["tldr"] = tldr
    for k in ("kind", "channelId"):
        if item.get(k):
            s[k] = item[k]

    blocks = item.get("blocks")
    if not blocks and item.get("text"):
        blocks = text_to_blocks(item["text"])
    if not blocks:
        raise ValueError("본문이 없는 요약: %r" % item.get("title"))
    clean = []
    for idx, b in enumerate(blocks, 1):
        # type이 없거나 모르는 값이면 조용히 'p'로 떨어뜨리지 않는다 — 2026-12-06 사토시가
        # 블록 키를 "t"로 써서 h가 전부 p가 된 사고(§4-3 h 블록 누락 검사)의 입구를 막는다.
        if not isinstance(b, dict):
            raise ValueError("%s 블록 %d: 블록이 객체가 아님(%r) — {\"type\": \"h\"|\"p\", \"text\": ...} 형식이어야 합니다"
                             % (vid, idx, b))
        raw_type = b.get("type")
        if raw_type is None or not str(raw_type).strip():
            raise ValueError("%s 블록 %d: type 없음(키: %s) — 'h'/'p'로 지정해야 합니다"
                             % (vid, idx, sorted(b.keys())))
        t = str(raw_type).strip()
        if t not in ALL_BLOCK_TYPES:
            raise ValueError("%s 블록 %d: 알 수 없는 type %r(키: %s) — 'h'/'p'로 지정해야 합니다"
                             % (vid, idx, t, sorted(b.keys())))
        if t in ("ul", "ol"):
            items = [str(x) for x in (b.get("items") or []) if str(x).strip()]
            if items:
                clean.append({"type": t, "items": items})
        elif t in ("h", "callout", "p"):
            txt = str(b.get("text") or "").strip()
            if txt:
                clean.append({"type": t, "text": txt})
        elif t in VIZ_BLOCK_TYPES:
            nb = {"type": t}
            title = str((b or {}).get("title") or "").strip()
            if title:
                nb["title"] = title
            if t == "flow":
                steps = []
                for st in (b or {}).get("steps") or []:
                    if not isinstance(st, dict):
                        continue
                    label = str(st.get("label") or "").strip()
                    note = str(st.get("note") or "").strip()
                    if not label and not note:
                        continue
                    step = {}
                    if label:
                        step["label"] = label
                    if note:
                        step["note"] = note
                    steps.append(step)
                if steps:
                    nb["steps"] = steps
                    clean.append(nb)
            elif t == "bars":
                bars = []
                for it in (b or {}).get("items") or []:
                    if not isinstance(it, dict):
                        continue
                    label = str(it.get("label") or "").strip()
                    display = str(it.get("display") or "").strip()
                    if not label and not display:
                        continue
                    bar = {"label": label, "display": display}
                    v = it.get("value")
                    if v is not None and not isinstance(v, bool):
                        try:
                            fv = float(v)
                            bar["value"] = int(fv) if fv.is_integer() else fv
                        except (TypeError, ValueError):
                            bar["value"] = 0
                    tone = str(it.get("tone") or "").strip()
                    if tone in ("accent", "red", "blue", "amber"):
                        bar["tone"] = tone
                    bars.append(bar)
                if bars:
                    nb["items"] = bars
                    clean.append(nb)
            elif t == "compare":
                cols = []
                for col in (b or {}).get("cols") or []:
                    if not isinstance(col, dict):
                        continue
                    ctitle = str(col.get("title") or "").strip()
                    badge = str(col.get("badge") or "").strip()
                    points = [str(x).strip() for x in (col.get("points") or []) if str(x).strip()]
                    if not ctitle and not points:
                        continue
                    cdata = {"title": ctitle}
                    if badge:
                        cdata["badge"] = badge
                    cdata["points"] = points
                    cols.append(cdata)
                if cols:
                    nb["cols"] = cols
                    clean.append(nb)
            elif t == "donut":
                for k in ("centerLabel", "centerValue"):
                    val = _s((b or {}).get(k))
                    if val:
                        nb[k] = val
                items = []
                for it in (b or {}).get("items") or []:
                    if not isinstance(it, dict):
                        continue
                    label = _s(it.get("label"))
                    display = _s(it.get("display"))
                    value = _num(it.get("value"))
                    if not label and not display and value is None:
                        continue
                    item = {}
                    if label:
                        item["label"] = label
                    if value is not None:
                        item["value"] = value
                    if display:
                        item["display"] = display
                    tone = _tone(it.get("tone"))
                    if tone:
                        item["tone"] = tone
                    items.append(item)
                if items:
                    nb["items"] = items
                    clean.append(nb)
            elif t == "levels":
                unit = _s((b or {}).get("unit"))
                if unit:
                    nb["unit"] = unit
                levels = []
                for lv in (b or {}).get("levels") or []:
                    if not isinstance(lv, dict):
                        continue
                    label = _s(lv.get("label"))
                    price = _value(lv.get("price"))
                    if price is None and not label:
                        continue
                    item = {}
                    if price is not None:
                        item["price"] = price
                    if label:
                        item["label"] = label
                    tone = _tone(lv.get("tone"))
                    if tone:
                        item["tone"] = tone
                    levels.append(item)
                if levels:
                    nb["levels"] = levels
                    clean.append(nb)
            elif t == "timeline":
                events = []
                for ev in (b or {}).get("events") or []:
                    if not isinstance(ev, dict):
                        continue
                    time = _s(ev.get("time"))
                    etitle = _s(ev.get("title"))
                    note = _s(ev.get("note"))
                    if not time and not etitle and not note:
                        continue
                    item = {}
                    if time:
                        item["time"] = time
                    if etitle:
                        item["title"] = etitle
                    if note:
                        item["note"] = note
                    events.append(item)
                if events:
                    nb["events"] = events
                    clean.append(nb)
            elif t == "stats":
                items = []
                for it in (b or {}).get("items") or []:
                    if not isinstance(it, dict):
                        continue
                    label = _s(it.get("label"))
                    value = _value(it.get("value"))
                    sub = _s(it.get("sub"))
                    if not label and value is None and not sub:
                        continue
                    item = {}
                    if label:
                        item["label"] = label
                    if value is not None:
                        item["value"] = value
                    if sub:
                        item["sub"] = sub
                    tone = _tone(it.get("tone"))
                    if tone:
                        item["tone"] = tone
                    items.append(item)
                if items:
                    nb["items"] = items
                    clean.append(nb)
            elif t == "table":
                headers = [_s(h) for h in ((b or {}).get("headers") or [])]
                rows = []
                for row in (b or {}).get("rows") or []:
                    if not isinstance(row, (list, tuple)):
                        continue
                    cells = [_s(c) for c in row]
                    if not any(cells):
                        continue
                    rows.append(cells)
                if any(headers):
                    nb["headers"] = headers
                if rows:
                    nb["rows"] = rows
                if any(headers) or rows:
                    clean.append(nb)
            elif t == "svg":
                raw = (b or {}).get("svg")
                body = "" if raw is None else str(raw)
                body = body.strip()  # 바깥 공백만 정리 — 내부는 그대로 보존
                if not body:
                    print("경고: svg 블록에 그림이 없어 건너뜀", file=sys.stderr)
                    continue
                if not body[:4].lower() == "<svg":
                    print("경고: svg 블록이 <svg>로 시작하지 않아 건너뜀", file=sys.stderr)
                    continue
                nb["svg"] = body
                caption = _s((b or {}).get("caption"))
                if caption:
                    nb["caption"] = caption
                clean.append(nb)
    if not clean:
        raise ValueError("본문 블록이 모두 비어 있음: %r" % item.get("title"))
    if len(clean) >= 2 and not any(b.get("type") == "h" for b in clean):
        msg = ("%s: 소제목(h) 블록 0개 — 블록 %d개가 한 덩어리 문단으로 그려진다. "
               "소제목으로 의도한 블록의 type을 'h'로 지정해야 한다" % (vid, len(clean)))
        if replacing:
            print("경고: " + msg, file=sys.stderr)
        else:
            raise ValueError(msg)
    s["blocks"] = clean
    return s


def load_date_file(date_str):
    path = os.path.join(DATA, date_str + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return path, json.load(f)
    return path, {"date": date_str, "label": date_label(date_str), "updatedAt": None, "summaries": []}


def rebuild_index():
    """data/*.json을 훑어 index.json을 다시 만든다."""
    dates = []
    for path in glob.glob(os.path.join(DATA, "*.json")):
        name = os.path.basename(path)
        m = re.match(r"^(\d{4}-\d{2}-\d{2})\.json$", name)
        if not m:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except Exception as e:  # noqa: BLE001
            print("경고: %s 읽기 실패 (%s)" % (name, e), file=sys.stderr)
            continue
        sums = doc.get("summaries") or []
        dates.append({
            "date": m.group(1),
            "label": doc.get("label") or date_label(m.group(1)),
            "count": len(sums),
            "file": "data/" + name,
            "updatedAt": doc.get("updatedAt"),
        })
    dates.sort(key=lambda d: d["date"], reverse=True)
    stamps = [d["updatedAt"] for d in dates if d.get("updatedAt")]
    updated = max(stamps) if stamps else iso(now_kst())
    for d in dates:
        d.pop("updatedAt", None)
    index = {"site": "📺 유튜브 상세 요약", "updatedAt": updated, "dates": dates}
    return index


def write_share_page(s, date_str):
    """카톡 등 SNS 미리보기(OG 썸네일·제목)를 위한 정적 공유 페이지를 만든다."""
    vid = (s.get("videoId") or s.get("id") or "").strip()
    if not vid or not re.match(r"^[A-Za-z0-9_-]+$", vid):
        return
    os.makedirs(SHARE_DIR, exist_ok=True)
    ch = (s.get("channel") or "").strip()
    title_raw = (s.get("title") or "피클 유튜브 요약").strip()
    og_title = f"[{ch}] {title_raw}" if ch else title_raw
    tldr = _s(s.get("tldr"))
    og_desc = f"{tldr} · 피클 유튜브 요약" if tldr else f"피클 유튜브 요약 · {date_str}"
    og_img = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    target = f"../?d={date_str}&v={vid}"
    doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta name="color-scheme" content="light dark" />
<title>{html.escape(og_title)}</title>
<meta property="og:type" content="website" />
<meta property="og:title" content="{html.escape(og_title)}" />
<meta property="og:description" content="{html.escape(og_desc)}" />
<meta property="og:image" content="{html.escape(og_img)}" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{html.escape(og_title)}" />
<meta name="twitter:description" content="{html.escape(og_desc)}" />
<meta name="twitter:image" content="{html.escape(og_img)}" />
<meta http-equiv="refresh" content="0; url={html.escape(target)}" />
<style>
  body {{ margin:0; min-height:100vh; display:grid; place-items:center; font-family:-apple-system,BlinkMacSystemFont,"Pretendard",sans-serif; background:#f4f6fa; color:#334155; font-size:14px; }}
  @media (prefers-color-scheme:dark) {{ body {{ background:#0b0f17; color:#cbd5e1; }} a {{ color:#34d399; }} }}
  a {{ color:#059669; text-decoration:none; font-weight:600; }}
</style>
<script>location.replace({json.dumps(target)});</script>
</head>
<body>
<p>요약 페이지로 이동 중입니다… <a href="{html.escape(target)}">바로 보기</a></p>
</body>
</html>
"""
    with open(os.path.join(SHARE_DIR, vid + ".html"), "w", encoding="utf-8") as f:
        f.write(doc)


def rebuild_all_share_pages():
    count = 0
    for path in sorted(glob.glob(os.path.join(DATA, "*.json"))):
        name = os.path.basename(path)
        m = re.match(r"^(\d{4}-\d{2}-\d{2})\.json$", name)
        if not m:
            continue
        date_str = m.group(1)
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for s in doc.get("summaries") or []:
            write_share_page(s, date_str)
            count += 1
    print(f"공유 페이지 {count}건 생성 완료 → s/")


def main():
    ap = argparse.ArgumentParser(description="유튜브 요약을 사이트 데이터에 추가")
    ap.add_argument("input", nargs="?", help="요약 JSON 파일 경로 또는 - (표준입력)")
    ap.add_argument("--date", help="YYYY-MM-DD (입력에 없을 때)")
    ap.add_argument("--replace", action="store_true", help="같은 videoId를 덮어쓰기")
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    ap.add_argument("--rebuild-share", action="store_true", help="기존 전체 요약의 공유 HTML 생성")
    args = ap.parse_args()

    if args.rebuild_share:
        rebuild_all_share_pages()
        if not args.input:
            return

    if not args.input:
        ap.error("input 인자 또는 --rebuild-share 가 필요합니다")

    if args.input == "-":
        payload = json.load(sys.stdin)
    else:
        with open(args.input, encoding="utf-8") as f:
            payload = json.load(f)

    if isinstance(payload, list):
        items = payload
        date_str = args.date
        label = None
    elif isinstance(payload, dict):
        items = payload.get("summaries") or []
        date_str = args.date or payload.get("date")
        label = payload.get("label")
    else:
        raise SystemExit("입력은 배열 또는 {\"summaries\": [...]} 객체여야 합니다")

    if not items:
        raise SystemExit("추가할 요약이 없습니다")
    if not date_str:
        date_str = iso(now_kst())[:10]
    dt.date.fromisoformat(date_str)

    stamp = iso(now_kst())
    path, doc = load_date_file(date_str)
    if label:
        doc["label"] = label
    doc.setdefault("label", date_label(date_str))
    sums = doc.setdefault("summaries", [])
    have = {s.get("videoId") or s.get("id") for s in sums}

    added, skipped, replaced = 0, 0, 0
    try:
        for item in items:
            raw_vid = (item.get("videoId") or item.get("id") or "").strip()
            if raw_vid and raw_vid in have and not args.replace:
                skipped += 1
                print("건너뜀(이미 있음): %s %s" % (raw_vid, (item.get("title") or "").strip()), file=sys.stderr)
                continue
            replacing = bool(raw_vid) and raw_vid in have
            s = normalize(item, date_str, stamp, replacing=replacing)
            vid = s["videoId"]
            if replacing:
                for i, old in enumerate(sums):
                    if (old.get("videoId") or old.get("id")) == vid:
                        sums[i] = s
                        break
                replaced += 1
                continue
            sums.append(s)
            have.add(vid)
            added += 1
    except ValueError as e:
        raise SystemExit("오류: %s" % e)

    doc["updatedAt"] = stamp
    sums.sort(key=lambda x: x.get("publishedAt") or x.get("addedAt") or "", reverse=True)

    print("날짜 %s · 추가 %d · 갱신 %d · 건너뜀 %d → %s (%d편)"
          % (date_str, added, replaced, skipped, os.path.relpath(path, ROOT), len(sums)))

    if args.dry_run:
        print(json.dumps({"date": doc["date"], "label": doc["label"], "count": len(sums)},
                         ensure_ascii=False))
        return

    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # 날짜 파일을 쓴 뒤에 훑어야 새 날짜가 index에 들어간다
    index = rebuild_index()
    entry = None
    for d in index["dates"]:
        if d["date"] == date_str:
            entry = d
            break
    if entry:
        entry["count"] = len(sums)
        entry["label"] = doc["label"]
    index["updatedAt"] = stamp

    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for s in sums:
        write_share_page(s, date_str)
    print("index.json 갱신: %d일 / %d편" % (len(index["dates"]),
                                          sum(d["count"] for d in index["dates"])))


if __name__ == "__main__":
    main()
