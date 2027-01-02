#!/usr/bin/env python3
"""푸시 전 유튜브 요약 품질 검사 (사후 게이트).

`add_summaries.py`가 적재 단계에서 막는 것(빈 본문·type 누락·신규 h 0개) 위에 얹는
검사다. 적재가 끝난 `data/20??-??-??.json` 전체를 훑어, 화면이 깨지거나 규칙 원장
(RULES.md)의 문체·형식 기준에서 벗어난 요약을 찾는다.

사용법
    python3 scripts/check_quality.py                  # 전체 검사
    python3 scripts/check_quality.py --since 2026-12-07  # 그 날짜 이후 파일만
    python3 scripts/check_quality.py --quiet          # 건수 요약만
    python3 scripts/check_quality.py --data /tmp/x/data  # 다른 data 폴더(테스트용)
    python3 scripts/check_quality.py --strict-first-h # 도입 문단도 ERROR로

출력
    항목별 건수와 위반 목록, 마지막 줄에 `OK` 또는 `FAIL n`.
    ERROR가 하나라도 있으면 exit 1, 경고만 있으면 exit 0.
    (경고는 푸시를 막지 않는다. 사람이 읽고 판단하는 신호다.)

ERROR (푸시 금지)
    1. 블록 스키마 — blocks 비었음, 블록이 객체가 아님, type 누락/미지원 값
    2. 빈 텍스트 — h·p의 text가 비었거나 공백뿐
    3. 소제목 구조 — h 0개, h 연속, 마지막 블록이 h, 레거시 블록(ul·ol·callout·시각화) 사용
       (첫 블록이 h가 아닌 경우는 도입 문단일 수 있어 기본은 경고. --strict-first-h면 ERROR)
    4. 소제목 형식 — 양옆 공백 대시(—·–·-), 서술형 어미(다·요·습니다·합니다), 마침표 끝
       (글자 수는 RULES §2-3이 제한을 두지 않으므로 45자 초과는 WARN으로만 센다)
    5. 마크업 짝 — `**` 홀수, `==` 홀수, `==...==` 안 `==` 중첩, 원시 `<mark` 태그, `<strong>` 불균형
    6. 날짜 중복 — 같은 videoId가 두 날짜 파일 이상에 존재
    7. 분류 — category가 영문 소문자 슬러그가 아님, categoryLabel에 `·`·`,`
    8. addedAt — 누락 또는 YYYY-MM-DDTHH:MM 형식 아님
    3·4번은 새 형식 기준(2026-12-01 이후 날짜 파일 = 12월 적재분)에만 ERROR로 적용하고,
    그 이전 글은 같은 항목을 경고로만 표시한다(사용자가 11월분은 옛 기준으로 남겨 두기로 했다).

WARN (판단용)
    - 3인칭 보고체 의심 — 요약자가 화자를 바깥에서 서술했는지 사람이 확인할 신호
    - channel이 data/channels.json 키에 없음(신규 채널일 수 있음)
    - tldr(한 줄 요약) — 비었거나 너무 길면(90자 초과) 경고. 2027-01-02 이후 날짜 파일에서
      tldr이 없어도 경고만 낸다. 어느 경우에도 ERROR가 아니라 푸시를 막지 않는다.
    - 2026-11-28T22:00 이전 적재분의 본문 300자 미만·문단 안 줄바꿈·본문 목록 기호

이 스크립트는 JSON을 고치지 않는다. 읽기만 한다.
"""

import argparse
import datetime as dt
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KST = dt.timezone(dt.timedelta(hours=9))

# 새 형식(§2-3) 기준을 ERROR로 적용하는 시작점 — 2026-12-01 이후 날짜 파일(12월 적재분).
# 2026-11-28T22:00은 문단 경계 렌더 기준이고, 문체·소제목 기준선은 12월부터 적용했다
# (사용자 결정: 11월분은 옛 기준 그대로 남긴다 — 11-29·11-30 소제목도 손대지 않음).
NEW_FORMAT_FROM_DATE = "2026-12-01"
# 옛 글 본문 경고(300자 미만·문단 안 줄바꿈·목록 기호)를 적용하는 기준점.
LEGACY_BODY_BEFORE = dt.datetime(2026, 11, 28, 22, 0, tzinfo=KST)
# 한 줄 요약(tldr) 도입일 — 이 날짜 이후 날짜 파일에서 tldr이 없으면 WARN.
TLDR_FROM_DATE = "2027-01-02"
TLDR_MAX_LEN = 90
TLDR_MIN_LEN = 20

BLOCK_TYPES = ("h", "p", "ul", "ol", "callout", "flow", "bars", "compare",
               "donut", "levels", "timeline", "stats", "table", "svg")
LEGACY_BLOCK_TYPES = ("ul", "ol", "callout", "flow", "bars", "compare",
                      "donut", "levels", "timeline", "stats", "table", "svg")

HEAD_MAX_LEN = 45
HEAD_DASH = re.compile(r"\s[—–-]\s")
HEAD_SENTENCE = re.compile(r"(다|요|습니다|합니다)$")
HEAD_PERIOD = re.compile(r"[.。]$")
ADDED_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

# 3인칭 보고체 의심 — 전달 동사와 1인칭 표지
RELAY = re.compile(r"(밝혔습니다|밝혔다|전했습니다|전했다|설명했습니다|설명했다|"
                   r"지적했습니다|지적했다|언급했습니다|언급했다|말했습니다|말했다|"
                   r"단언합니다|단언했다|강조했습니다|강조했다|주장했습니다|주장했다|"
                   r"전망했습니다|전망했다|당부했습니다|당부했다|진단했습니다|진단했다|"
                   r"덧붙였습니다|덧붙였다|평가했습니다|평가했다|분석했습니다|분석했다)")
FIRST_PERSON = re.compile(r"(저는|제가|나는|내가)")
NAME_RELAY = re.compile(r"\*\*([가-힣A-Za-z0-9·]{2,12})\*\*\s*(?:은|는|이|가)\s"
                        r"[^.]{0,80}?(밝혔|말했|전했|강조했|설명했|지적했|언급했|단언|주장했)")

THIRD_PERSON_NOTE = ("※ 판단 기준: 요약자가 화자를 바깥에서 서술한 경우(예: `타쿠는 ~라고 단언합니다`)만 문제다. "
                     "화자 본인이 그렇게 말한 화법이나 제3자 인용은 그대로 둔다.")

ERROR_LABELS = ("블록 스키마", "빈 텍스트", "소제목 구조", "소제목 형식",
                "마크업 짝", "날짜 중복", "분류", "addedAt")
WARN_LABELS = ("3인칭 의심", "첫 소제목 전 도입 문단", "소제목 길이(권장)",
               "옛 글 소제목/구조", "옛 글 본문", "채널 미등록", "tldr")

MAX_LIST = 10  # 항목별로 보여 줄 위반 건수 상한


def parse_added_at(value):
    """addedAt을 KST datetime으로. 알아볼 수 없으면 None."""
    if not value or not isinstance(value, str):
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d.astimezone(KST)


def text_fields(block):
    """마크업 검사를 할 문자열들 — text와 items."""
    out = []
    txt = block.get("text")
    if isinstance(txt, str):
        out.append(txt)
    items = block.get("items")
    if isinstance(items, list):
        for it in items:
            if isinstance(it, str):
                out.append(it)
    return out


def markup_problems(text):
    """마크업 짝 문제를 종류별로 돌려준다."""
    probs = []
    if text.count("**") % 2:
        probs.append("`**` 홀수(%d개)" % text.count("**"))
    if text.count("==") % 2:
        probs.append("`==` 홀수(%d개)" % text.count("=="))
    else:
        for m in re.finditer(r"==(.*?)==", text, re.S):
            if "==" in m.group(1):
                probs.append("`==...==` 안에 `==` 중첩")
                break
    if re.search(r"<\s*mark\b", text, re.I):
        probs.append("원시 `<mark` 태그")
    opens = len(re.findall(r"<strong\b", text, re.I))
    closes = len(re.findall(r"</strong\s*>", text, re.I))
    if opens != closes:
        probs.append("`<strong>` 여닫음 불균형(%d/%d)" % (opens, closes))
    return probs


class Report:
    def __init__(self):
        self.errors = {k: [] for k in ERROR_LABELS}
        self.warns = {k: [] for k in WARN_LABELS}
        self.legacy_struct = 0   # 옛 글 소제목/구조 위반 총건수(표시용)

    def error(self, label, where, detail=""):
        self.errors[label].append((where, detail))

    def warn(self, label, where, detail=""):
        self.warns[label].append((where, detail))

    def count(self, label):
        return len(self.errors[label])

    def total_errors(self):
        return sum(self.count(k) for k in ERROR_LABELS)

    def total_warns(self):
        return sum(len(v) for v in self.warns.values()) + self.legacy_struct


def load_channel_keys(data_dir):
    path = os.path.join(data_dir, "channels.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return set(doc.keys()) if isinstance(doc, dict) else set()
    except (OSError, ValueError):
        return set()


def check_summary(rep, date_str, summary, in_new_scope, channel_keys, strict_first_h):
    vid = summary.get("videoId") or summary.get("id") or "(videoId 없음)"
    where = "%s %s" % (date_str, vid)
    title = (summary.get("title") or "").strip()

    # 8) addedAt
    added_raw = summary.get("addedAt")
    if not added_raw or not isinstance(added_raw, str) or not ADDED_AT.match(added_raw.strip()):
        rep.error("addedAt", where, "addedAt=%r (YYYY-MM-DDTHH:MM 형식이어야 함)" % (added_raw,))

    # tldr(한 줄 요약) — 선택 필드, 문제는 모두 WARN(푸시를 막지 않는다)
    if "tldr" in summary:
        raw_tldr = summary.get("tldr")
        tldr_txt = raw_tldr.strip() if isinstance(raw_tldr, str) else ""
        if not tldr_txt:
            rep.warn("tldr", where, "tldr이 비었음 — 값을 채우거나 필드를 빼야 한다")
        else:
            if len(tldr_txt) > TLDR_MAX_LEN:
                rep.warn("tldr", where, "tldr %d자(%d자 초과): %r"
                         % (len(tldr_txt), TLDR_MAX_LEN, tldr_txt[:50]))
            if len(tldr_txt) < TLDR_MIN_LEN:
                rep.warn("tldr", where, "tldr %d자(너무 짧음): %r"
                         % (len(tldr_txt), tldr_txt[:50]))
            if "\n" in tldr_txt:
                rep.warn("tldr", where, "tldr에 줄바꿈 — 한 줄로 쓰는 필드")
    elif date_str >= TLDR_FROM_DATE:
        rep.warn("tldr", where, "tldr 없음 — %s 이후 새 요약은 tldr을 채운다" % TLDR_FROM_DATE)

    # 7) 분류
    cat = summary.get("category") or ""
    if not re.fullmatch(r"[a-z]+", str(cat)):
        rep.error("분류", where, "category=%r (영문 소문자 슬러그가 아님)" % (cat,))
    label = summary.get("categoryLabel") or ""
    if "·" in str(label) or "," in str(label):
        rep.error("분류", where, "categoryLabel=%r (`·`·`,`로 묶으면 안 됨)" % (label,))

    # 1) 블록 스키마
    blocks = summary.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        rep.error("블록 스키마", where, "blocks가 비었거나 배열이 아님")
        blocks = blocks if isinstance(blocks, list) else []
    types = []
    for idx, b in enumerate(blocks):
        if not isinstance(b, dict):
            rep.error("블록 스키마", where, "블록 %d: 객체가 아님(%r)" % (idx, b))
            types.append(None)
            continue
        raw_type = b.get("type")
        if raw_type is None or not str(raw_type).strip():
            rep.error("블록 스키마", where, "블록 %d: type 없음(키: %s)" % (idx, sorted(b.keys())))
            types.append(None)
            continue
        t = str(raw_type).strip()
        types.append(t)
        if t not in BLOCK_TYPES:
            rep.error("블록 스키마", where, "블록 %d: 알 수 없는 type %r" % (idx, t))
            continue
        # 2) 빈 텍스트
        if t in ("h", "p"):
            txt = b.get("text")
            if not isinstance(txt, str) or not txt.strip():
                rep.error("빈 텍스트", where, "블록 %d(%s): text가 비었음" % (idx, t))
        # 5) 마크업 짝
        for text in text_fields(b):
            for prob in markup_problems(text):
                rep.error("마크업 짝", where, "블록 %d(%s): %s" % (idx, t, prob))

    # 3·4) 소제목 구조·형식 — 새 형식 기준(12-01 이후 적재분)만 ERROR
    h_count = sum(1 for t in types if t == "h")
    struct = []
    head = []
    if h_count == 0:
        struct.append("소제목(h) 0개 — 본문이 한 덩어리로 그려진다")
    if types and types[0] != "h":
        if strict_first_h:
            struct.append("첫 블록이 h가 아님(%s)" % types[0])
        elif types[0] == "p" and in_new_scope:
            rep.warn("첫 소제목 전 도입 문단", where,
                     "첫 블록이 h가 아님(%s) — 화자의 도입 문단이면 그대로 두고, "
                     "소제목을 p로 저장한 것이면 h로 고친다" % types[0])
    for i in range(len(types) - 1):
        if types[i] == "h" and types[i + 1] == "h":
            struct.append("소제목(h) 연속(%d·%d번째)" % (i + 1, i + 2))
            break
    if types and types[-1] == "h":
        struct.append("마지막 블록이 h")
    legacy = [t for t in types if t in LEGACY_BLOCK_TYPES]
    if legacy:
        struct.append("레거시 블록 사용(%s)" % ", ".join(sorted(set(legacy))))
    head_long = []
    for b, t in zip(blocks, types):
        if t == "h" and isinstance(b, dict):
            text = b.get("text") if isinstance(b.get("text"), str) else ""
            t2 = text.strip()
            if HEAD_DASH.search(text):
                head.append("소제목 `—` 대시 분할: %r" % t2[:60])
            if HEAD_SENTENCE.search(t2):
                head.append("소제목이 서술형 어미로 끝남: %r" % t2[:60])
            if HEAD_PERIOD.search(t2):
                head.append("소제목이 마침표로 끝남: %r" % t2[:60])
            if len(t2) > HEAD_MAX_LEN:
                # 글자 수 제한은 RULES §2-3이 "두지 않는다"고 한 항목이라 ERROR가 아니라 권장 경고다.
                head_long.append("소제목 %d자(45자 초과): %r" % (len(t2), t2[:60]))

    for d in head_long:
        rep.warn("소제목 길이(권장)", where, d)

    if in_new_scope:
        for d in struct:
            rep.error("소제목 구조", where, d)
        for d in head:
            rep.error("소제목 형식", where, d)
    else:
        # 옛 글은 같은 항목을 경고로만 센다(목록은 몇 건만).
        rep.legacy_struct += len(struct) + len(head)
        for d in (struct + head)[:2]:
            rep.warn("옛 글 소제목/구조", where, d)

    # 본문 기준(WARN) — 2026-11-28T22:00 이전 적재분에 한해
    added = parse_added_at(added_raw)
    body = " ".join(b.get("text", "") for b in blocks
                    if isinstance(b, dict) and b.get("type") == "p" and isinstance(b.get("text"), str))
    if added and added < LEGACY_BODY_BEFORE:
        if len(body) < 300:
            rep.warn("옛 글 본문", where, "본문 %d자(300자 미만)" % len(body))
        for b in blocks:
            if not (isinstance(b, dict) and b.get("type") == "p"):
                continue
            txt = b.get("text") if isinstance(b.get("text"), str) else ""
            if "\n" in txt or re.search(r"<br\s*/?>", txt, re.I):
                rep.warn("옛 글 본문", where, "문단 안 줄바꿈: %r" % txt[:40])
                break
        for b in blocks:
            if not (isinstance(b, dict) and b.get("type") == "p"):
                continue
            txt = b.get("text") if isinstance(b.get("text"), str) else ""
            if re.match(r"^\s*(?:[-•·]|\*(?!\*)|\d+\.)\s", txt):
                rep.warn("옛 글 본문", where, "본문 목록 기호: %r" % txt[:40])
                break

    # 3인칭 보고체 의심(WARN) — 판단은 사람이
    relay = len(RELAY.findall(body))
    fp = len(FIRST_PERSON.findall(body))
    named = NAME_RELAY.search(body)
    if (relay >= 3 and fp == 0) or named:
        bits = ["전달 동사 %d회·1인칭 표지 %d회" % (relay, fp)]
        if named:
            bits.append("`**%s**` 3인칭 서술" % named.group(1))
        rep.warn("3인칭 의심", where, "%s | %s" % (" · ".join(bits), title[:40]))

    # 채널 확인(WARN)
    if channel_keys and summary.get("channel") not in channel_keys:
        rep.warn("채널 미등록", where, "channel=%r (data/channels.json에 없음)"
                 % (summary.get("channel"),))


def run(args):
    data_dir = args.data or os.path.join(ROOT, "data")
    files = sorted(glob.glob(os.path.join(data_dir, "20??-??-??.json")))
    if args.since:
        files = [f for f in files if os.path.basename(f)[:10] >= args.since]
    if not files:
        print("검사할 data/20??-??-??.json 파일이 없습니다 (%s)" % data_dir)
        print("OK")
        return 0

    channel_keys = load_channel_keys(data_dir)
    rep = Report()
    total = 0
    for path in files:
        date_str = os.path.basename(path)[:10]
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError) as e:
            rep.error("블록 스키마", "%s %s" % (date_str, "(파일)"), "JSON 읽기 실패: %s" % e)
            continue
        summaries = doc.get("summaries")
        if not isinstance(summaries, list):
            rep.error("블록 스키마", "%s %s" % (date_str, "(파일)"), "summaries 배열이 없음")
            continue
        for s in summaries:
            if not isinstance(s, dict):
                rep.error("블록 스키마", "%s %s" % (date_str, "(파일)"), "요약이 객체가 아님")
                continue
            total += 1
            in_new_scope = date_str >= NEW_FORMAT_FROM_DATE
            check_summary(rep, date_str, s, in_new_scope, channel_keys, args.strict_first_h)

    # 6) 날짜 중복 — 필터와 무관하게 전체 파일을 훑어 판단한다.
    in_scope_files = set(files)
    all_files = sorted(glob.glob(os.path.join(data_dir, "20??-??-??.json")))
    all_seen = {}
    for path in all_files:
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        for s in doc.get("summaries") or []:
            if not isinstance(s, dict):
                continue
            vid = s.get("videoId") or s.get("id")
            if vid:
                all_seen.setdefault(vid, []).append((os.path.basename(path)[:10], path))
    for vid, places in all_seen.items():
        dates = sorted(set(p[0] for p in places))
        if len(dates) < 2:
            continue
        if not any(p[1] in in_scope_files for p in places):
            continue
        rep.error("날짜 중복", "%s %s" % (dates[-1], vid),
                  "같은 videoId가 %s에 있음" % " · ".join(dates))

    print_report(rep, data_dir, len(files), total, args.quiet)
    errs = rep.total_errors()
    return 1 if errs else 0


def print_report(rep, data_dir, file_count, total, quiet):
    head = "유튜브 요약 품질 검사 — %s (%d일 · %s편)" % (
        os.path.relpath(data_dir, ROOT) if data_dir.startswith(ROOT) else data_dir,
        file_count, format(total, ","))
    print(head)
    print("신규 형식 기준: %s 이후 날짜 파일 (그 이전 글은 같은 항목도 경고)" % NEW_FORMAT_FROM_DATE)

    if not quiet:
        print("\n항목별 ERROR")
        for k in ERROR_LABELS:
            print("  %-12s %d" % (k, rep.count(k)))
        print("항목별 WARN")
        for k in rep.warns:
            n = len(rep.warns[k]) + (rep.legacy_struct if k == "옛 글 소제목/구조" else 0)
            print("  %-18s %d" % (k, n))
        errs = rep.total_errors()
        warns = rep.total_warns()
        print("\nERROR %d건 / WARN %d건" % (errs, warns))

        for k in ERROR_LABELS:
            items = rep.errors[k]
            if not items:
                continue
            print("\n[ERROR] %s (%d)" % (k, len(items)))
            for where, detail in items[:MAX_LIST]:
                print("  ✗ %s — %s" % (where, detail))
            if len(items) > MAX_LIST:
                print("  … 외 %d건" % (len(items) - MAX_LIST))
        for k, items in rep.warns.items():
            if not items:
                continue
            print("\n[WARN] %s (%d%s)" % (
                k, len(items) + (rep.legacy_struct if k == "옛 글 소제목/구조" else 0),
                " · 옛 글 전체 위반 포함" if k == "옛 글 소제목/구조" and rep.legacy_struct else ""))
            for where, detail in items[:MAX_LIST]:
                print("  ! %s — %s" % (where, detail))
            if len(items) > MAX_LIST:
                print("  … 외 %d건" % (len(items) - MAX_LIST))
            if k == "3인칭 의심":
                print("  " + THIRD_PERSON_NOTE)
    else:
        print("ERROR %d건 / WARN %d건" % (rep.total_errors(), rep.total_warns()))

    errs = rep.total_errors()
    print("")
    print("OK" if errs == 0 else "FAIL %d" % errs)


def main():
    ap = argparse.ArgumentParser(description="유튜브 요약 푸시 전 품질 검사")
    ap.add_argument("--since", help="YYYY-MM-DD — 그 날짜 이후 파일만 검사")
    ap.add_argument("--quiet", action="store_true", help="건수 요약만 출력")
    ap.add_argument("--data", help="data 폴더 경로(기본: 저장소의 data/)")
    ap.add_argument("--strict-first-h", action="store_true",
                    help="첫 블록이 h가 아닌 것도 ERROR로 본다(기본은 도입 문단 허용)")
    args = ap.parse_args()
    if args.since:
        try:
            dt.date.fromisoformat(args.since)
        except ValueError:
            ap.error("--since는 YYYY-MM-DD 형식이어야 합니다")
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
