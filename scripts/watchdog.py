import json, os, sys, urllib.request, urllib.error
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
import re


def clean_topic(raw):
    """알림 이름을 ntfy 가 받는 모양으로 정리.
    https://ntfy.sh/이름 처럼 주소째 넣었거나 따옴표, 띄어쓰기, 줄바꿈이 섞여도 이름만 남김"""
    t = (raw or "").strip().strip("\"'").strip()
    if "/" in t:
        t = [x for x in t.split("/") if x.strip()][-1] if t.strip("/") else ""
    t = t.split("?")[0].split("#")[0]
    return re.sub(r"[^-_A-Za-z0-9]", "", t)


TOPIC = clean_topic(os.environ.get("NTFY_TOPIC", ""))
# 2026-12-09부터 3번 컴퓨터는 하루 두 번 07시, 16시에만 전체 조회 (월 판매량용)
# auto_run.ps1 의 RunHours, index.html 의 RUN_HOURS 와 맞출 것
RUN_HOURS = (7, 16)
RUN_GRACE_MIN = 100    # 조회 시작 뒤 이 시간(분)이 지나도 그 조회 기록이 없으면 알림 (473개 한 번에 50분 정도)
FINE_LIMIT_MIN = 40    # 10분 조회가 이 시간(분) 넘게 비면 알림
REPEAT_MIN = 180       # 고장이 계속되면 이 간격(분)마다 다시 알림
WINDOW_MIN = 35        # 반복 알림 판정 폭 (30분마다 도는 감시 주기보다 조금 크게)

SITES = [("추적3 네이버", "data")]
FINE_OFF = {"추적3 네이버"}  # 10분 조회 없음


def to_dt(s):
    return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=KST)


def newest_full(path):
    d = json.load(open(path, encoding="utf-8"))
    best = ""
    for rec in d.values():
        if isinstance(rec, dict):
            for t in rec:
                if len(t) >= 16 and t[4] == "-" and t > best:
                    best = t
    return best


PARTIAL_RATIO = 0.9   # 한 번 조회에서 products.txt 링크의 90%보다 적게 모이면 "일부만 수집" 알림


def last_due_slot(now):
    """지금 기준으로 이미 끝났어야 하는 가장 최근 정기 조회 시각 (07시 또는 16시)"""
    for back in range(3):
        day = (now - timedelta(days=back)).date()
        for h in sorted(RUN_HOURS, reverse=True):
            slot = datetime(day.year, day.month, day.day, h, tzinfo=KST)
            if now - slot >= timedelta(minutes=RUN_GRACE_MIN):
                return slot
    return None


def list_ids():
    """products.txt 에 있는 상품번호 (지금 조회 대상)"""
    ids = set()
    try:
        for line in open("products.txt", encoding="utf-8"):
            m = re.match(r"\s*(https?://\S+)", line)
            if m:
                n = re.search(r"/products/(\d+)", m.group(1))
                if n:
                    ids.add(n.group(1))
    except Exception as e:
        print("products.txt 못 읽음", e)
    return ids


def products_between(path, start, end):
    """start 이상 end 미만 시각 칸에 기록이 있는 상품번호 (키 = 채널_상품번호_옵션)"""
    d = json.load(open(path, encoding="utf-8"))
    got = set()
    for key, rec in d.items():
        if not isinstance(rec, dict):
            continue
        parts = key.split("_")
        pid = parts[1] if len(parts) > 1 else key
        for t in rec:
            if len(t) >= 16 and t[4] == "-" and start <= to_dt(t) < end:
                got.add(pid)
                break
    return got


def fine_meta(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return "", ""
    m = d.get("_meta") or {}
    last = m.get("last", "")
    if not last:
        for k, v in d.items():
            if k != "_meta" and isinstance(v, dict):
                for t in v:
                    if t > last:
                        last = t
    return last, m.get("store", "")


def slot_alert(since):
    """정기 조회 하나에 알림은 두 번까지만 (끝났어야 할 때 바로, 3시간 뒤 한 번 더). 새벽에 3시간마다 울리지 않게"""
    return any(RUN_GRACE_MIN + k * REPEAT_MIN <= since < RUN_GRACE_MIN + k * REPEAT_MIN + WINDOW_MIN for k in (0, 1))


def should_alert(lag, limit):
    if lag < limit:
        return False
    return ((lag - limit) % REPEAT_MIN) < WINDOW_MIN


def push(title, message):
    if not TOPIC:
        print("NTFY_TOPIC 비어 있음, 알림 못 보냄:", title, message)
        return
    body = json.dumps({"topic": TOPIC, "title": title, "message": message,
                       "priority": 5, "tags": ["warning"]}).encode("utf-8")
    req = urllib.request.Request("https://ntfy.sh/", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except urllib.error.HTTPError as e:
        # ntfy 가 거절한 이유를 로그에 남김 (알림 이름 값 자체는 깃허브가 *** 로 가림)
        detail = e.read().decode("utf-8", "replace")[:300]
        print(f"알림 거절됨 HTTP {e.code}: {detail} / 알림 이름 글자 수 {len(TOPIC)}")
        raise
    print("알림 보냄:", title)


def main():
    now = datetime.now(KST)
    if os.environ.get("TEST_ALERT") == "1":
        push("추적3 감시 테스트", "추적3 깃허브 감시 프로그램에서 보낸 테스트 알림이에요. 이게 보이면 이상 알림도 이렇게 와요.")
        return
    problems = []
    for name, base in SITES:
        full = newest_full(f"{base}/history.json")
        if not full:
            # 아직 첫 조회 전(설치 중)이면 알림 없이 넘어감. 첫 기록이 생긴 뒤부터 멈춤을 감시
            print(name, "아직 수집 기록 없음 (첫 조회 전), 알림 안 보냄")
            continue
        slot = last_due_slot(now)
        if full and slot:
            # 정기 조회(07시, 16시)가 끝났어야 할 때가 지났는데 그 조회 기록이 없으면 멈춤 알림
            since = (now - slot).total_seconds() / 60
            slot_s = slot.strftime("%m월 %d일 %H시")
            print(name, "전체 조회 최근", full, "끝났어야 할 정기 조회", slot_s, "지난 분", int(since))
            if to_dt(full) < slot:
                if slot_alert(since):
                    problems.append((f"{name} 정기 조회 빠짐",
                                     f"{name} {slot_s} 조회 기록이 없어요. 최근 기록 {full.replace('T', ' ')}. 수집 컴퓨터 꺼짐, 크롬 닫힘, 로그인 풀림을 확인해 주세요."))
            else:
                try:
                    # 한 번 조회가 한 시간을 살짝 넘길 수 있어서 정기 조회 시각부터 3시간 안 기록을 한 번으로 셈
                    ids = list_ids()
                    got = products_between(f"{base}/history.json", slot, slot + timedelta(hours=3))
                    if ids:
                        got &= ids
                    print(name, slot_s, "조회 상품 수", len(got), "목록", len(ids))
                    if ids and len(got) < len(ids) * PARTIAL_RATIO and slot_alert(since):
                        problems.append((f"{name} 일부만 수집",
                                         f"{name} {slot_s} 조회에서 상품 {len(got)}개만 모였어요 (목록 {len(ids)}개). 특정 상품이 로그인을 요구하거나 크롬 탭이 막혔는지 확인해 주세요."))
                except Exception as e:
                    print(name, "상품 수 점검 실패", e)
        fine, store = fine_meta(f"{base}/history_fine.json")
        if fine and name not in FINE_OFF:
            # 새벽 0시~6시는 10분 조회를 쉬는 시간이라 6시부터 센다
            start = now.replace(hour=6, minute=0, second=0, microsecond=0)
            if now.hour < 6:
                continue
            ref = max(to_dt(fine), start)
            lag = (now - ref).total_seconds() / 60
            print(name, "10분 조회 최근", fine, "지연(분)", int(lag))
            if should_alert(lag, FINE_LIMIT_MIN):
                problems.append((f"{name} {store or ''} 10분 조회 멈춤".replace("  ", " "),
                                 f"{name} {store or ''} 10분 조회가 {int(lag)}분째 없어요. 최근 {fine.replace('T', ' ')}."))
    for t, m in problems:
        push(t, m)
    if not problems:
        print("이상 없음")


if __name__ == "__main__":
    main()
