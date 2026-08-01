"""
TimeCraft: MLB 卡牌大師 — 智慧型專注與高績效目標追蹤平台
單檔 Streamlit 應用程式。資料儲存在本機 timecraft_data.json，重新啟動也不會遺失。
執行方式： streamlit run app.py

功能總覽：
- AI 智慧輕重緩急評估：新增任務時自動評估「普通種子 🌱」或「高級種子 🔥」
  （若設定環境變數 OPENAI_API_KEY 會呼叫 OpenAI API 判斷，否則使用規則式備援）
- 三種任務類型 x 防作弊驗證：
    💻 電腦專注類：分頁離開監控（Page Visibility API），累積離開超過 30 秒判定失敗
    🏋️ 實體行動類：計時結束需當場拍照證明（st.camera_input）
    🥤 生活習慣類：時間視窗 + 一天限打卡一次
- 驗證通過 → 發放對應卡包（📦 普通卡包 / 🎁 高級卡包）
- MLB 球員卡抽卡系統（R / SR / SSR，機率照企劃書設定）
- 個人卡冊、看板球星、SSR 抽中彩帶特效
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import json
import os
import uuid
import time
import random
from datetime import datetime, date, timedelta, time as dt_time

try:
    from streamlit_javascript import st_javascript
    HAS_JS = True
except ImportError:
    HAS_JS = False

# ----------------------------------------------------------------------------
# 基本設定
# ----------------------------------------------------------------------------

st.set_page_config(page_title="TimeCraft: MLB 卡牌大師", page_icon="🎴", layout="wide")

DATA_FILE = "timecraft_data.json"

WEIGHT_MAP = {"高": 3, "中": 2, "低": 1}

TASK_TYPE_KEY = {
    "💻 電腦專注類": "computer",
    "🏋️ 實體行動類": "physical",
    "🥤 生活習慣類": "habit",
}
TASK_TYPES = list(TASK_TYPE_KEY.keys())

NORMAL_PACK_ODDS = {"R": 0.80, "SR": 0.17, "SSR": 0.03}
PREMIUM_PACK_ODDS = {"SR": 0.85, "SSR": 0.15}

AWAY_LIMIT_SECONDS = 30

DEFAULT_DATA = {
    "tasks": [],      # {id,title,weight,status,timeSpent,task_type,verify_type,seed_type,
                       #  verified,pack_awarded,checkin_date,habit_window,goal_id,createdAt,completedAt}
    "goals": [],       # {id, title, targetDate, level}  level: 季/月/週
    "history": {},     # "YYYY-MM-DD" -> {"completed_weight": int, "total_weight": int, "focus_minutes": int}
    "streak": {"count": 0, "last_date": None},
    "packs": [],        # {id, type: normal/premium, obtained_at}
    "cards": [],         # {id, card_id, rarity, obtained_at}
    "featured_card_id": None,
    "use_ai_grading": True,   # 是否優先用 AI 依球員知名度評定卡片稀有度（需 OPENAI_API_KEY，否則自動退回統計分級）
}

# ----------------------------------------------------------------------------
# MLB 卡池
# ----------------------------------------------------------------------------

CARD_POOL = [
    {"id": "r01", "name": "Mookie Betts", "rarity": "R", "team": "Los Angeles Dodgers", "note": "多屆金手套外野手，攻守俱佳的全能球星。"},
    {"id": "r02", "name": "Ronald Acuña Jr.", "rarity": "R", "team": "Atlanta Braves", "note": "聯盟頂級的五拍工具人，速度與力量兼具。"},
    {"id": "r03", "name": "José Altuve", "rarity": "R", "team": "Houston Astros", "note": "身材矮小卻擁有驚人擊球威力的二壘手。"},
    {"id": "r04", "name": "Freddie Freeman", "rarity": "R", "team": "Los Angeles Dodgers", "note": "穩定高打擊率的左打一壘手代表。"},
    {"id": "r05", "name": "Fernando Tatís Jr.", "rarity": "R", "team": "San Diego Padres", "note": "充滿爆發力與明星魅力的游擊手。"},
    {"id": "r06", "name": "Corbin Carroll", "rarity": "R", "team": "Arizona Diamondbacks", "note": "新生代速度型外野好手。"},
    {"id": "r07", "name": "Bobby Witt Jr.", "rarity": "R", "team": "Kansas City Royals", "note": "攻守兼備的當代游擊新星。"},
    {"id": "r08", "name": "Julio Rodríguez", "rarity": "R", "team": "Seattle Mariners", "note": "陽光開朗、實力堅強的外野明星。"},
    {"id": "r09", "name": "Juan Soto", "rarity": "R", "team": "New York Mets", "note": "擁有頂級選球眼的強打外野手。"},
    {"id": "r10", "name": "Vladimir Guerrero Jr.", "rarity": "R", "team": "Toronto Blue Jays", "note": "承襲父輩天賦的重砲一壘手。"},
    {"id": "r11", "name": "Corey Seager", "rarity": "R", "team": "Texas Rangers", "note": "季後賽舞台上屢建奇功的游擊手。"},
    {"id": "r12", "name": "Yordan Alvarez", "rarity": "R", "team": "Houston Astros", "note": "揮棒兇猛、長打火力驚人的指定打擊。"},
    {"id": "sr01", "name": "Aaron Judge", "rarity": "SR", "team": "New York Yankees", "note": "身材魁梧的美聯全壘打王。"},
    {"id": "sr02", "name": "Mike Trout", "rarity": "SR", "team": "Los Angeles Angels", "note": "被譽為當代最完整的五拍球星。"},
    {"id": "sr03", "name": "Framber Valdez", "rarity": "SR", "team": "Houston Astros", "note": "滾地球製造機，控球精湛的左投王牌。"},
    {"id": "sr04", "name": "Gerrit Cole", "rarity": "SR", "team": "New York Yankees", "note": "賽揚獎等級的強力右投先發。"},
    {"id": "sr05", "name": "Paul Skenes", "rarity": "SR", "team": "Pittsburgh Pirates", "note": "火球狂潮般登場的新生代投手怪物。"},
    {"id": "sr06", "name": "Bryce Harper", "rarity": "SR", "team": "Philadelphia Phillies", "note": "從小成名、屢獲MVP榮耀的重砲打者。"},
    {"id": "sr07", "name": "Kyle Schwarber", "rarity": "SR", "team": "Philadelphia Phillies", "note": "轟天巨砲式的強力左打指定打擊。"},
    {"id": "sr08", "name": "Manny Machado", "rarity": "SR", "team": "San Diego Padres", "note": "攻守兼具的三壘防線超級球星。"},
    {"id": "ssr01", "name": "大谷翔平 50-50 紀念卡", "rarity": "SSR", "team": "Los Angeles Dodgers", "note": "史上首位單季50轟50盜成員，投打二刀流傳奇。"},
    {"id": "ssr02", "name": "Aaron Judge 62轟美聯紀錄紀念卡", "rarity": "SSR", "team": "New York Yankees", "note": "打破美聯單季全壘打紀錄的歷史性一刻。"},
    {"id": "ssr03", "name": "Mike Trout 三冠打者紀念卡", "rarity": "SSR", "team": "Los Angeles Angels", "note": "生涯多次獲選MVP的世代最強打者紀念版本。"},
    {"id": "ssr04", "name": "Ichiro Suzuki 名人堂紀念卡", "rarity": "SSR", "team": "Seattle Mariners", "note": "生涯安打傳奇，日美跨海名人堂球星。"},
]

RARITY_STYLE = {
    "R": {"border": "#B0B0B0", "glow": "0 0 8px rgba(176,176,176,0.6)", "label": "R · 明星賽級"},
    "SR": {"border": "#FFD700", "glow": "0 0 16px rgba(255,215,0,0.8)", "label": "SR · MVP傳奇"},
    "SSR": {"border": "linear-gradient(135deg,#ff0080,#7928ca,#00d4ff,#ffea00)", "glow": "0 0 24px rgba(255,0,150,0.9)", "label": "SSR · 歷史紀念卡"},
}


# ----------------------------------------------------------------------------
# 動態 MLB 全球員卡池（呼叫 statsapi.mlb.com，失敗則回退到上方靜態卡池）
# ----------------------------------------------------------------------------

MLB_STATS_BASE = "https://statsapi.mlb.com/api/v1"
CARD_CACHE_FILE = "mlb_card_pool_cache.json"
CACHE_TTL_HOURS = 24
SSR_TOP_N = 5     # 統計分級備援：每項數據排行榜前 N 名 -> SSR
SR_TOP_N = 25      # 統計分級備援：每項數據排行榜前 N 名（不含 SSR）-> SR
AI_GRADE_BATCH_SIZE = 40   # 每次送給 AI 評分的球員數量


def mlb_photo_url(player_id):
    return (
        "https://img.mlbstatic.com/mlb-photos/image/upload/"
        "d_people:generic:headshot:silo:current.png/w_420,q_auto:best/v1/"
        f"people/{player_id}/headshot/silo/current"
    )


def _fetch_leader_ids(category, stat_group, season, limit=30):
    """呼叫 MLB 排行榜 API，回傳 (id, 名次) 的 dict，用於統計分級備援。"""
    import requests
    resp = requests.get(
        f"{MLB_STATS_BASE}/stats/leaders",
        params={
            "leaderCategories": category,
            "season": season,
            "sportId": 1,
            "statGroup": stat_group,
            "limit": limit,
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    ranked = {}
    rank = 0
    for cat in data.get("leagueLeaders", []):
        for entry in cat.get("leaders", []):
            person = entry.get("person", {})
            pid = person.get("id")
            if pid is not None and pid not in ranked:
                ranked[pid] = rank
                rank += 1
    return ranked


def _ai_grade_batch(players):
    """players: [{id,name,team,position}, ...]（id 為 MLB 數字球員 id）。
    請 AI 依球員知名度／生涯成就評定稀有度，回傳 {id: "SSR"/"SR"/"R"}；失敗回傳 None。
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key or not players:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        lines = "\n".join(f"{p['id']}|{p['name']}|{p['position']}|{p['team']}" for p in players)
        prompt = (
            "你是資深 MLB 球評。請根據你對「每位球員本身」的知名度、生涯成就與當前實力，"
            "為以下球員各自評定卡牌稀有度，只能三選一：\n"
            "SSR：歷史級／名人堂等級／當代聯盟最頂尖巨星、常年MVP候選\n"
            "SR：明星賽等級、球隊主力、有一定知名度的球星\n"
            "R：一般現役登錄球員\n\n"
            "球員清單（格式：id|姓名|守備位置|球隊）：\n"
            f"{lines}\n\n"
            "請只回傳一個 JSON object，key 為球員 id（字串），value 為 \"SSR\"、\"SR\" 或 \"R\"，"
            "不要有任何其他文字、說明或 markdown 標記。"
        )
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max(300, len(players) * 12),
            response_format={"type": "json_object"},
        )
        raw = resp.choices[0].message.content.strip()
        parsed = json.loads(raw)
        result = {}
        for p in players:
            val = parsed.get(p["id"]) or parsed.get(str(p["id"]))
            if val in ("SSR", "SR", "R"):
                result[str(p["id"])] = val
        return result or None
    except Exception:
        return None


def fetch_dynamic_card_pool(season=None, force=False, use_ai=True):
    """全動態抓取 MLB 現役球員名冊。
    優先用 AI 依球員知名度／生涯成就分級（需 OPENAI_API_KEY，逐批送出以控制成本）；
    AI 不可用或該批次評分失敗時，自動退回 OPS/ERA 排行榜統計分級。
    結果會快取到本機檔案（CACHE_TTL_HOURS 小時內重用）。任何一步失敗都會回退到靜態卡池 CARD_POOL。
    """
    season = season or date.today().year
    ai_key_present = bool(os.environ.get("OPENAI_API_KEY"))
    want_ai = use_ai and ai_key_present

    if not force and os.path.exists(CARD_CACHE_FILE):
        try:
            with open(CARD_CACHE_FILE, "r", encoding="utf-8") as f:
                cached = json.load(f)
            cached_at = datetime.fromisoformat(cached["cached_at"])
            same_mode = cached.get("used_ai") == want_ai
            if same_mode and cached.get("season") == season and datetime.now() - cached_at < timedelta(hours=CACHE_TTL_HOURS):
                return cached["pool"], cached_at, True
        except Exception:
            pass

    try:
        import requests
        resp = requests.get(
            f"{MLB_STATS_BASE}/sports/1/players",
            params={"season": season},
            timeout=20,
        )
        resp.raise_for_status()
        people = resp.json().get("people", [])
        if not people:
            raise ValueError("empty roster from MLB API")

        ops_rank = _fetch_leader_ids("onBasePlusSlugging", "hitting", season, limit=SR_TOP_N + SSR_TOP_N)
        era_rank = _fetch_leader_ids("earnedRunAverage", "pitching", season, limit=SR_TOP_N + SSR_TOP_N)

        def stats_rarity_for(pid):
            r1 = ops_rank.get(pid)
            r2 = era_rank.get(pid)
            best = min([r for r in (r1, r2) if r is not None], default=None)
            if best is None:
                return "R"
            if best < SSR_TOP_N:
                return "SSR"
            if best < SR_TOP_N:
                return "SR"
            return "R"

        entries = []
        for p in people:
            pid = p.get("id")
            name = p.get("fullName")
            if not pid or not name:
                continue
            team = (p.get("currentTeam") or {}).get("name", "自由球員")
            position = (p.get("primaryPosition") or {}).get("abbreviation", "")
            entries.append({
                "id": f"mlb-{pid}",
                "player_id": pid,
                "name": name,
                "rarity": stats_rarity_for(pid),
                "team": team,
                "note": f"{position} · {team}（依本季 OPS/ERA 排行榜自動分級）",
                "photo_url": mlb_photo_url(pid),
                "graded_by": "stats",
            })

        if not entries:
            raise ValueError("empty pool after processing")

        ai_graded_count = 0
        if want_ai:
            for i in range(0, len(entries), AI_GRADE_BATCH_SIZE):
                chunk = entries[i:i + AI_GRADE_BATCH_SIZE]
                ai_result = _ai_grade_batch([
                    {"id": str(e["player_id"]), "name": e["name"], "team": e["team"], "position": e["note"].split(" · ")[0]}
                    for e in chunk
                ])
                if not ai_result:
                    continue
                for e in chunk:
                    val = ai_result.get(str(e["player_id"]))
                    if val:
                        e["rarity"] = val
                        e["graded_by"] = "ai"
                        e["note"] = f"{e['note'].split('（')[0]}（由 AI 依球員知名度與生涯成就評定）"
                        ai_graded_count += 1

        cached_at = datetime.now()
        try:
            with open(CARD_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "cached_at": cached_at.isoformat(),
                        "season": season,
                        "pool": entries,
                        "used_ai": want_ai,
                        "ai_graded_count": ai_graded_count,
                    },
                    f, ensure_ascii=False,
                )
        except Exception:
            pass
        return entries, cached_at, True
    except Exception:
        return CARD_POOL, None, False


def get_card_pool():
    """回傳目前使用中的卡池（一個 session 內只會嘗試抓取一次，避免每次互動都打 API）。"""
    if "card_pool" not in st.session_state:
        use_ai = st.session_state.data.get("use_ai_grading", True)
        pool, cached_at, is_live = fetch_dynamic_card_pool(use_ai=use_ai)
        st.session_state.card_pool = pool
        st.session_state.card_pool_cached_at = cached_at
        st.session_state.card_pool_is_live = is_live
    return st.session_state.card_pool


def refresh_card_pool():
    use_ai = st.session_state.data.get("use_ai_grading", True)
    pool, cached_at, is_live = fetch_dynamic_card_pool(force=True, use_ai=use_ai)
    st.session_state.card_pool = pool
    st.session_state.card_pool_cached_at = cached_at
    st.session_state.card_pool_is_live = is_live


# ----------------------------------------------------------------------------
# 資料存取
# ----------------------------------------------------------------------------

def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for key, val in DEFAULT_DATA.items():
                data.setdefault(key, json.loads(json.dumps(val)))
            return data
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_DATA))


def save_data():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(st.session_state.data, f, ensure_ascii=False, indent=2)


def today_str():
    return date.today().isoformat()


# ----------------------------------------------------------------------------
# 初始化 session_state
# ----------------------------------------------------------------------------

if "data" not in st.session_state:
    st.session_state.data = load_data()

if "timer_running" not in st.session_state:
    st.session_state.timer_running = False
if "timer_start" not in st.session_state:
    st.session_state.timer_start = None
if "timer_task_id" not in st.session_state:
    st.session_state.timer_task_id = None
if "timer_mode" not in st.session_state:
    st.session_state.timer_mode = "正數計時器"
if "pomodoro_phase" not in st.session_state:
    st.session_state.pomodoro_phase = "focus"  # focus / break
if "away_seconds" not in st.session_state:
    st.session_state.away_seconds = 0
if "last_drawn_card" not in st.session_state:
    st.session_state.last_drawn_card = None


# ----------------------------------------------------------------------------
# AI 輕重緩急評估
# ----------------------------------------------------------------------------

PREMIUM_KEYWORDS = [
    "期末考", "考試", "截止", "deadline", "專案", "project", "報告",
    "健身", "高強度", "面試", "簡報", "上線", "發表", "比賽", "驗收",
]


def _heuristic_seed(title, weight, type_key):
    lower_title = title.lower()
    if any(k.lower() in lower_title for k in PREMIUM_KEYWORDS):
        return "premium"
    if weight == "高":
        return "premium"
    if type_key == "physical" and weight != "低":
        return "premium"
    return "normal"


def ai_evaluate_seed(title, weight, type_key):
    """回傳 'normal' 或 'premium'。若有 OPENAI_API_KEY 會嘗試呼叫 AI，失敗則退回規則式判斷。"""
    api_key = os.environ.get("OPENAI_API_KEY")
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            prompt = (
                f"任務標題：{title}\n權重：{weight}\n任務類型：{type_key}\n"
                "請判斷這個任務屬於「一般日常維護型任務」還是「高重要性/高緊急性/深度專注型任務」。"
                "只回答英文單字 normal 或 premium，不要有其他文字。"
            )
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=5,
            )
            answer = resp.choices[0].message.content.strip().lower()
            if "premium" in answer:
                return "premium"
            if "normal" in answer:
                return "normal"
        except Exception:
            pass
    return _heuristic_seed(title, weight, type_key)


# ----------------------------------------------------------------------------
# 業務邏輯：任務 / 目標 / 打卡統計
# ----------------------------------------------------------------------------

def ensure_today_history():
    h = st.session_state.data["history"]
    if today_str() not in h:
        h[today_str()] = {"completed_weight": 0, "total_weight": 0, "focus_minutes": 0}


def recompute_today_history():
    """依目前任務清單重新計算今日的權重達成率（只統計今天建立的任務）。"""
    ensure_today_history()
    tasks_today = [t for t in st.session_state.data["tasks"] if t["createdAt"] == today_str()]
    total = sum(WEIGHT_MAP[t["weight"]] for t in tasks_today)
    done = sum(WEIGHT_MAP[t["weight"]] for t in tasks_today if t["status"] == "done")
    st.session_state.data["history"][today_str()]["total_weight"] = total
    st.session_state.data["history"][today_str()]["completed_weight"] = done


def update_streak():
    """若今天有任一任務完成，且尚未計入streak，則更新連續天數。"""
    streak = st.session_state.data["streak"]
    tasks_today = [t for t in st.session_state.data["tasks"] if t["createdAt"] == today_str()]
    has_done_today = any(t["status"] == "done" for t in tasks_today)
    if not has_done_today:
        return
    last = streak["last_date"]
    if last == today_str():
        return  # 今天已經算過了
    if last == (date.today() - timedelta(days=1)).isoformat():
        streak["count"] += 1
    else:
        streak["count"] = 1
    streak["last_date"] = today_str()


def add_task(title, weight, task_type_label, goal_id, habit_window=None):
    type_key = TASK_TYPE_KEY[task_type_label]
    seed_type = ai_evaluate_seed(title, weight, type_key)
    st.session_state.data["tasks"].append({
        "id": str(uuid.uuid4())[:8],
        "title": title,
        "weight": weight,
        "status": "pending",
        "timeSpent": 0,
        "task_type": task_type_label,
        "verify_type": type_key,
        "seed_type": seed_type,
        "verified": False,
        "pack_awarded": False,
        "checkin_date": None,
        "habit_window": habit_window,
        "goal_id": goal_id,
        "createdAt": today_str(),
        "completedAt": None,
    })
    recompute_today_history()
    save_data()


def grant_pack(seed_type):
    st.session_state.data["packs"].append({
        "id": str(uuid.uuid4())[:8],
        "type": seed_type,  # normal / premium
        "obtained_at": today_str(),
    })


def toggle_task(task_id):
    """勾選框：pending -> done 時需已通過驗證（電腦/實體類）；done -> pending 為取消（卡包不收回）。"""
    for t in st.session_state.data["tasks"]:
        if t["id"] != task_id:
            continue
        if t["status"] == "pending":
            if t["verify_type"] in ("computer", "physical") and not t.get("verified"):
                st.warning("這類任務需要先到「專注計時」頁面完成驗證，才能標記為完成。")
                return
            t["status"] = "done"
            t["completedAt"] = today_str()
            if not t.get("pack_awarded"):
                grant_pack(t["seed_type"])
                t["pack_awarded"] = True
        else:
            t["status"] = "pending"
    recompute_today_history()
    update_streak()
    save_data()


def finish_and_verify(task_id, passed):
    """專注計時頁結束時呼叫：驗證通過則標記完成並發放卡包。"""
    for t in st.session_state.data["tasks"]:
        if t["id"] == task_id:
            t["verified"] = passed
            if passed and t["status"] == "pending":
                t["status"] = "done"
                t["completedAt"] = today_str()
                if not t.get("pack_awarded"):
                    grant_pack(t["seed_type"])
                    t["pack_awarded"] = True
    recompute_today_history()
    update_streak()
    save_data()


def checkin_habit(task_id):
    for t in st.session_state.data["tasks"]:
        if t["id"] != task_id:
            continue
        if t.get("checkin_date") == today_str():
            st.warning("今天已經打卡過了，明天再來吧！")
            return
        window = t.get("habit_window")
        if window:
            start_s, end_s = window
            now_t = datetime.now().time()
            start_t = datetime.strptime(start_s, "%H:%M").time()
            end_t = datetime.strptime(end_s, "%H:%M").time()
            in_window = (start_t <= now_t <= end_t) if start_t <= end_t else (now_t >= start_t or now_t <= end_t)
            if not in_window:
                st.error(f"目前不在允許打卡的時間範圍（{start_s} ~ {end_s}）內。")
                return
        t["checkin_date"] = today_str()
        t["status"] = "done"
        t["verified"] = True
        t["completedAt"] = today_str()
        if not t.get("pack_awarded"):
            grant_pack(t["seed_type"])
            t["pack_awarded"] = True
        st.success("打卡成功！已獲得卡包 🎉")
    recompute_today_history()
    update_streak()
    save_data()


def delete_task(task_id):
    st.session_state.data["tasks"] = [t for t in st.session_state.data["tasks"] if t["id"] != task_id]
    recompute_today_history()
    save_data()


def add_goal(title, target_date, level):
    st.session_state.data["goals"].append({
        "id": str(uuid.uuid4())[:8],
        "title": title,
        "targetDate": target_date.isoformat(),
        "level": level,
    })
    save_data()


def delete_goal(goal_id):
    st.session_state.data["goals"] = [g for g in st.session_state.data["goals"] if g["id"] != goal_id]
    for t in st.session_state.data["tasks"]:
        if t.get("goal_id") == goal_id:
            t["goal_id"] = None
    save_data()


def goal_progress(goal_id):
    linked = [t for t in st.session_state.data["tasks"] if t.get("goal_id") == goal_id]
    if not linked:
        return 0.0
    total = sum(WEIGHT_MAP[t["weight"]] for t in linked)
    done = sum(WEIGHT_MAP[t["weight"]] for t in linked if t["status"] == "done")
    return 0.0 if total == 0 else round(done / total * 100, 1)


def add_focus_minutes(task_id, minutes):
    if minutes <= 0:
        return
    for t in st.session_state.data["tasks"]:
        if t["id"] == task_id:
            t["timeSpent"] += minutes
    ensure_today_history()
    st.session_state.data["history"][today_str()]["focus_minutes"] += minutes
    save_data()


def weighted_completion_rate(day_str):
    h = st.session_state.data["history"].get(day_str)
    if not h or h["total_weight"] == 0:
        return 0
    return round(h["completed_weight"] / h["total_weight"] * 100, 1)


# ----------------------------------------------------------------------------
# 業務邏輯：卡包 / 抽卡
# ----------------------------------------------------------------------------

def open_pack(pack_id):
    packs = st.session_state.data["packs"]
    pack = next((p for p in packs if p["id"] == pack_id), None)
    if not pack:
        return None
    odds = NORMAL_PACK_ODDS if pack["type"] == "normal" else PREMIUM_PACK_ODDS
    pool = get_card_pool()
    rarity = random.choices(list(odds.keys()), weights=list(odds.values()))[0]
    candidates = [c for c in pool if c["rarity"] == rarity]
    if not candidates:
        # 萬一該稀有度暫時抽不到球員（例如動態卡池尚未含該級別），退而求其次抓任一張
        candidates = pool
    chosen = random.choice(candidates)
    st.session_state.data["cards"].append({
        "id": str(uuid.uuid4())[:8],
        "card_id": chosen["id"],
        "rarity": chosen["rarity"],
        "obtained_at": today_str(),
    })
    st.session_state.data["packs"] = [p for p in packs if p["id"] != pack_id]
    save_data()
    return chosen


def fire_confetti():
    st.components.v1.html(
        """
        <script src="https://cdn.jsdelivr.net/npm/canvas-confetti@1.9.2/dist/confetti.browser.min.js"></script>
        <script>
        if (window.confetti) {
            confetti({particleCount: 160, spread: 100, origin: {y: 0.6}});
            setTimeout(() => confetti({particleCount: 100, spread: 120, origin: {y: 0.4}}), 300);
        }
        </script>
        """,
        height=0,
    )


def render_card(card):
    style = RARITY_STYLE[card["rarity"]]
    if card["rarity"] == "SSR":
        border_css = (
            "border: 4px solid transparent; "
            f"background-image: linear-gradient(#111,#111), {style['border']}; "
            "background-origin: border-box; background-clip: padding-box, border-box;"
        )
    else:
        border_css = f"border: 4px solid {style['border']};"

    photo_url = card.get("photo_url")
    photo_html = (
        f'<img src="{photo_url}" style="width:96px;height:96px;object-fit:cover;'
        'border-radius:50%;margin:0 auto 6px auto;display:block;background:#222;" '
        'onerror="this.style.display=\'none\'" />'
        if photo_url else ""
    )

    html = f"""
    <div style="max-width:260px;margin:8px auto;padding:18px;border-radius:16px;{border_css}
                box-shadow:{style['glow']};background-color:#111;color:white;text-align:center;">
      <div style="font-size:11px;opacity:0.7;letter-spacing:1px;">{style['label']}</div>
      {photo_html}
      <div style="font-size:19px;font-weight:bold;margin:8px 0;">{card['name']}</div>
      <div style="font-size:12px;opacity:0.8;">{card['team']}</div>
      <div style="font-size:11px;margin-top:10px;opacity:0.9;line-height:1.5;">{card['note']}</div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def render_locked_card():
    st.markdown(
        """
        <div style="max-width:260px;margin:8px auto;padding:18px;border-radius:16px;
                    border:2px dashed #555;background-color:#1a1a1a;color:#555;
                    text-align:center;height:150px;display:flex;align-items:center;
                    justify-content:center;font-size:34px;">
          ?
        </div>
        """,
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# 頁面：總覽
# ----------------------------------------------------------------------------

def page_overview():
    st.subheader("總覽")
    recompute_today_history()

    pool = get_card_pool()
    featured_id = st.session_state.data.get("featured_card_id")
    if featured_id:
        card = next((c for c in pool if c["id"] == featured_id), None)
        if card:
            st.markdown("###### 🖼️ 我的看板球星")
            render_card(card)
            st.divider()

    rate = weighted_completion_rate(today_str())
    streak = st.session_state.data["streak"]["count"]
    owned_count = len(set(c["card_id"] for c in st.session_state.data["cards"]))

    last7 = [(date.today() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    week_rates = [weighted_completion_rate(d) for d in last7]
    week_avg = round(sum(week_rates) / len(week_rates), 1) if week_rates else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("今日達成率（權重）", f"{rate}%")
    c2.metric("連續打卡", f"{streak} 天")
    c3.metric("本週平均達成率", f"{week_avg}%")
    c4.metric("卡冊收集進度", f"{owned_count} / {len(pool)}")

    st.progress(min(int(rate), 100) / 100)

    col_a, col_b = st.columns([1.3, 1])

    with col_a:
        st.markdown("**近 7 日達成率**")
        df = pd.DataFrame({"日期": last7, "達成率": week_rates})
        fig = px.line(df, x="日期", y="達成率", markers=True, range_y=[0, 100])
        fig.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with col_b:
        st.markdown("**時間分配（依任務類型）**")
        tasks = st.session_state.data["tasks"]
        cat_time = {}
        for t in tasks:
            cat_time[t["task_type"]] = cat_time.get(t["task_type"], 0) + t["timeSpent"]
        if sum(cat_time.values()) > 0:
            fig2 = px.pie(names=list(cat_time.keys()), values=list(cat_time.values()), hole=0.4)
            fig2.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("尚無專注時間紀錄，去「專注計時」頁面開始計時吧。")

    st.markdown("**專注熱力圖（近 70 天）**")
    render_heatmap()


def render_heatmap():
    days = [(date.today() - timedelta(days=i)) for i in range(69, -1, -1)]
    values = [weighted_completion_rate(d.isoformat()) for d in days]

    weeks = (len(days) + 6) // 7
    grid = [[None] * weeks for _ in range(7)]
    for idx, (d, v) in enumerate(zip(days, values)):
        week_idx = idx // 7
        weekday = d.weekday()  # 0=Mon
        grid[weekday][week_idx] = v

    fig = go.Figure(data=go.Heatmap(
        z=grid,
        colorscale="Teal",
        showscale=False,
        xgap=3,
        ygap=3,
        zmin=0,
        zmax=100,
    ))
    fig.update_yaxes(
        tickvals=list(range(7)),
        ticktext=["一", "二", "三", "四", "五", "六", "日"],
        autorange="reversed",
    )
    fig.update_xaxes(visible=False)
    fig.update_layout(height=200, margin=dict(l=30, r=10, t=10, b=10))
    st.plotly_chart(fig, use_container_width=True)


# ----------------------------------------------------------------------------
# 頁面：任務
# ----------------------------------------------------------------------------

def page_tasks():
    st.subheader("任務")

    with st.expander("＋ 新增任務", expanded=False):
        with st.form("add_task_form", clear_on_submit=True):
            title = st.text_input("任務名稱")
            col1, col2, col3 = st.columns(3)
            weight = col1.selectbox("權重", list(WEIGHT_MAP.keys()), index=1)
            task_type_label = col2.selectbox("任務類型", TASK_TYPES)
            goals = st.session_state.data["goals"]
            goal_options = {"（不指定目標）": None}
            goal_options.update({g["title"]: g["id"] for g in goals})
            goal_label = col3.selectbox("所屬目標", list(goal_options.keys()))

            habit_window = None
            if TASK_TYPE_KEY[task_type_label] == "habit":
                st.caption("🥤 生活習慣類：可選填允許打卡的時間範圍（不勾選代表全天皆可，一天限打卡一次）")
                use_window = st.checkbox("限定打卡時間範圍")
                if use_window:
                    hc1, hc2 = st.columns(2)
                    start_t = hc1.time_input("開始時間", value=dt_time(9, 0))
                    end_t = hc2.time_input("結束時間", value=dt_time(21, 0))
                    habit_window = (start_t.strftime("%H:%M"), end_t.strftime("%H:%M"))

            submitted = st.form_submit_button("新增（AI 將自動評估種子等級）")
            if submitted and title.strip():
                add_task(title.strip(), weight, task_type_label, goal_options[goal_label], habit_window)
                st.rerun()

    tasks = [t for t in st.session_state.data["tasks"] if t["createdAt"] == today_str()]
    if not tasks:
        st.info("今天還沒有任務，先新增一個吧。")
        return

    total = sum(WEIGHT_MAP[t["weight"]] for t in tasks)
    done = sum(WEIGHT_MAP[t["weight"]] for t in tasks if t["status"] == "done")
    st.progress(0 if total == 0 else done / total, text=f"達成率 {0 if total == 0 else round(done / total * 100, 1)}%")

    for t in tasks:
        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([0.38, 0.16, 0.2, 0.14, 0.12])

            seed_label = "🌱 普通種子" if t["seed_type"] == "normal" else "🔥 高級種子"
            label = f"~~{t['title']}~~" if t["status"] == "done" else t["title"]
            c1.markdown(
                f"**{label}**  \n<span style='font-size:12px;color:gray'>{t['task_type']} · {t['weight']}權重 · 已累積 {t['timeSpent']} 分鐘</span>",
                unsafe_allow_html=True,
            )
            c2.markdown(f"<span style='font-size:12px'>{seed_label}</span>", unsafe_allow_html=True)

            verify_type = t["verify_type"]
            if verify_type == "habit":
                if t["status"] == "done":
                    c3.success("已打卡 ✅")
                else:
                    if c3.button("打卡", key=f"checkin_{t['id']}"):
                        checkin_habit(t["id"])
                        st.rerun()
            else:
                icon = "💻" if verify_type == "computer" else "🏋️"
                if t["status"] == "done":
                    c3.success("已完成 ✅")
                elif t.get("verified"):
                    c3.info("驗證通過")
                else:
                    c3.markdown(f"<span style='font-size:12px;color:gray'>{icon} 至「專注計時」驗證</span>", unsafe_allow_html=True)

            if verify_type != "habit":
                checked = c4.checkbox("完成", value=(t["status"] == "done"), key=f"chk_{t['id']}")
                if checked != (t["status"] == "done"):
                    toggle_task(t["id"])
                    st.rerun()

            if c5.button("刪除", key=f"del_{t['id']}"):
                delete_task(t["id"])
                st.rerun()


# ----------------------------------------------------------------------------
# 頁面：目標 OKR
# ----------------------------------------------------------------------------

def page_goals():
    st.subheader("目標 OKR")

    with st.expander("＋ 新增目標", expanded=False):
        with st.form("add_goal_form", clear_on_submit=True):
            title = st.text_input("目標名稱")
            col1, col2 = st.columns(2)
            level = col1.selectbox("層級", ["季目標", "月目標", "週計畫"])
            target_date = col2.date_input("目標日期", value=date.today() + timedelta(days=30))
            submitted = st.form_submit_button("新增目標")
            if submitted and title.strip():
                add_goal(title.strip(), target_date, level)
                st.rerun()

    goals = st.session_state.data["goals"]
    if not goals:
        st.info("尚未建立任何目標。")
        return

    for g in goals:
        progress = goal_progress(g["id"])
        linked_count = len([t for t in st.session_state.data["tasks"] if t.get("goal_id") == g["id"]])
        with st.container(border=True):
            c1, c2 = st.columns([0.85, 0.15])
            c1.markdown(f"**{g['title']}**  \n<span style='font-size:12px;color:gray'>{g['level']} · 目標日 {g['targetDate']} · 連結 {linked_count} 個任務</span>", unsafe_allow_html=True)
            if c2.button("刪除", key=f"delgoal_{g['id']}"):
                delete_goal(g["id"])
                st.rerun()
            st.progress(progress / 100, text=f"{progress}%")


# ----------------------------------------------------------------------------
# 頁面：專注計時（含防作弊驗證）
# ----------------------------------------------------------------------------

POMODORO_FOCUS_SEC = 25 * 60
POMODORO_BREAK_SEC = 5 * 60


def page_timer():
    st.subheader("專注計時")

    tasks = [
        t for t in st.session_state.data["tasks"]
        if t["status"] == "pending" and t["verify_type"] in ("computer", "physical")
    ]
    if not tasks:
        st.info("目前沒有待驗證的「電腦專注類」或「實體行動類」任務。生活習慣類任務請至「任務」頁面直接打卡。")
        return

    id_to_title = {
        t["id"]: f"{t['title']}（{'💻 電腦專注' if t['verify_type'] == 'computer' else '🏋️ 實體行動'}）"
        for t in tasks
    }
    default_idx = 0
    if st.session_state.timer_task_id in id_to_title:
        default_idx = list(id_to_title.keys()).index(st.session_state.timer_task_id)

    selected_id = st.selectbox(
        "選擇要專注的任務",
        options=list(id_to_title.keys()),
        format_func=lambda x: id_to_title[x],
        index=default_idx,
    )
    if selected_id != st.session_state.timer_task_id:
        st.session_state.away_seconds = 0
        st.session_state.timer_running = False
        st.session_state.timer_start = None
    st.session_state.timer_task_id = selected_id

    selected_task = next(t for t in tasks if t["id"] == selected_id)
    verify_type = selected_task["verify_type"]

    if verify_type == "computer":
        st.caption(f"💻 電腦專注類：切換分頁累積超過 {AWAY_LIMIT_SECONDS} 秒將判定驗證失敗。")
        if not HAS_JS:
            st.caption("⚠️ 未安裝 streamlit-javascript，無法自動監控分頁切換（安裝後即可啟用，見 requirements.txt）。")
    else:
        st.caption("🏋️ 實體行動類：計時結束需當場拍照證明才能完成驗證。")

    mode = st.radio("計時模式", ["番茄鐘 (25/5)", "正數計時器"], horizontal=True,
                     index=0 if st.session_state.timer_mode == "番茄鐘 (25/5)" else 1)
    st.session_state.timer_mode = mode

    placeholder = st.empty()
    away_placeholder = st.empty()

    c1, c2, c3 = st.columns(3)
    start_clicked = c1.button("開始", disabled=st.session_state.timer_running)
    pause_clicked = c2.button("暫停", disabled=not st.session_state.timer_running)
    finish_clicked = c3.button("結束並記錄")

    if start_clicked:
        st.session_state.timer_running = True
        st.session_state.timer_start = time.time()
        st.session_state.away_seconds = 0

    if pause_clicked and st.session_state.timer_running:
        elapsed = time.time() - st.session_state.timer_start
        minutes = int(elapsed // 60)
        add_focus_minutes(selected_id, minutes)
        st.session_state.timer_running = False
        st.session_state.timer_start = None

    photo_ok = True
    if verify_type == "physical":
        photo = st.camera_input("當場拍照證明", key=f"cam_{selected_id}")
        photo_ok = photo is not None
        if not photo_ok:
            st.caption("📸 尚未拍照，倒數結束後仍需完成拍照才能通過驗證。")

    if finish_clicked:
        if st.session_state.timer_running and st.session_state.timer_start:
            elapsed = time.time() - st.session_state.timer_start
            minutes = int(elapsed // 60)
            add_focus_minutes(selected_id, minutes)
        st.session_state.timer_running = False
        st.session_state.timer_start = None

        if verify_type == "computer":
            passed = st.session_state.away_seconds <= AWAY_LIMIT_SECONDS
        else:
            passed = photo_ok

        finish_and_verify(selected_id, passed)

        if passed:
            seed = selected_task["seed_type"]
            pack_label = "📦 普通卡包" if seed == "normal" else "🎁 高級卡包"
            st.success(f"✅ 驗證通過！已記錄本次專注時間，獲得 {pack_label}，前往「卡包」頁面拆封吧！")
        else:
            reason = "切換分頁時間過長" if verify_type == "computer" else "尚未完成拍照證明"
            st.error(f"❌ 驗證失敗（{reason}），本次未發放卡包，可重新計時再試一次。")

        st.session_state.away_seconds = 0
        st.rerun()

    if st.session_state.timer_running and st.session_state.timer_start:
        elapsed = time.time() - st.session_state.timer_start

        if verify_type == "computer":
            vis_state = "visible"
            if HAS_JS:
                try:
                    vis_state = st_javascript("document.visibilityState")
                except Exception:
                    vis_state = "visible"
            if vis_state == "hidden":
                st.session_state.away_seconds = st.session_state.get("away_seconds", 0) + 1
            away = st.session_state.get("away_seconds", 0)
            away_placeholder.markdown(f"🔍 分頁離開累積：**{away}s** / 上限 {AWAY_LIMIT_SECONDS}s")
            if away > AWAY_LIMIT_SECONDS:
                st.session_state.timer_running = False
                st.session_state.timer_start = None
                finish_and_verify(selected_id, False)
                st.error(f"❌ 偵測到分頁切換累積超過 {AWAY_LIMIT_SECONDS} 秒，驗證失敗，計時已中止。")
                st.session_state.away_seconds = 0
                st.rerun()

        if mode == "番茄鐘 (25/5)":
            phase_len = POMODORO_FOCUS_SEC if st.session_state.pomodoro_phase == "focus" else POMODORO_BREAK_SEC
            remaining = max(0, phase_len - elapsed)
            mm, ss = divmod(int(remaining), 60)
            phase_label = "專注中" if st.session_state.pomodoro_phase == "focus" else "休息中"
            placeholder.metric(phase_label, f"{mm:02d}:{ss:02d}")
            if remaining <= 0:
                if st.session_state.pomodoro_phase == "focus":
                    add_focus_minutes(selected_id, POMODORO_FOCUS_SEC // 60)
                    st.session_state.pomodoro_phase = "break"
                else:
                    st.session_state.pomodoro_phase = "focus"
                st.session_state.timer_start = time.time()
        else:
            mm, ss = divmod(int(elapsed), 60)
            placeholder.metric("已專注", f"{mm:02d}:{ss:02d}")

        time.sleep(1)
        st.rerun()
    else:
        placeholder.metric("計時器", "00:00")


# ----------------------------------------------------------------------------
# 頁面：卡包
# ----------------------------------------------------------------------------

def page_packs():
    st.subheader("卡包")

    packs = st.session_state.data["packs"]
    normal_packs = [p for p in packs if p["type"] == "normal"]
    premium_packs = [p for p in packs if p["type"] == "premium"]

    c1, c2 = st.columns(2)
    c1.metric("📦 普通卡包", len(normal_packs))
    c2.metric("🎁 高級卡包", len(premium_packs))

    st.caption("📦 普通卡包機率：R 80% ／ SR 17% ／ SSR 3%　　🎁 高級卡包機率：SR 85% ／ SSR 15%（保底 SR 起跳）")

    if not packs:
        st.info("目前沒有卡包，完成任務並通過驗證即可獲得！")
        return

    st.divider()
    for p in packs:
        label = "📦 普通卡包" if p["type"] == "normal" else "🎁 高級卡包"
        colA, colB = st.columns([0.7, 0.3])
        colA.markdown(f"**{label}**  \n<span style='font-size:12px;color:gray'>取得於 {p['obtained_at']}</span>", unsafe_allow_html=True)
        if colB.button("拆封", key=f"open_{p['id']}"):
            card = open_pack(p["id"])
            st.session_state.last_drawn_card = card
            st.rerun()

    if st.session_state.last_drawn_card:
        card = st.session_state.last_drawn_card
        st.divider()
        st.markdown("### 🎴 抽卡結果")
        render_card(card)
        if card["rarity"] == "SSR":
            st.balloons()
            fire_confetti()
        if st.button("關閉結果"):
            st.session_state.last_drawn_card = None
            st.rerun()


# ----------------------------------------------------------------------------
# 頁面：個人卡冊
# ----------------------------------------------------------------------------

def page_album():
    st.subheader("個人卡冊")

    pool = get_card_pool()
    is_live = st.session_state.get("card_pool_is_live", False)
    if is_live:
        st.caption(f"🌐 已連線 MLB 官方 API，全聯盟現役球員動態卡池，共 {len(pool)} 位球員。")
    else:
        st.caption("⚠️ 目前無法連線 MLB 官方 API，暫時使用內建範例卡池。可到「設定」頁面重試連線。")

    owned = st.session_state.data["cards"]
    owned_ids = set(c["card_id"] for c in owned)
    total = len(pool)
    got = len(owned_ids)

    st.markdown(f"**集郵圖鑑：目前收集進度 {got} / {total}**")
    st.progress(got / total if total else 0)

    keyword = st.text_input("🔍 搜尋球員姓名（球員眾多時可用來快速過濾）", "")

    tabs = st.tabs(["R", "SR", "SSR"])
    for tab, rarity in zip(tabs, ["R", "SR", "SSR"]):
        with tab:
            cards_of_rarity = [c for c in pool if c["rarity"] == rarity]
            if keyword.strip():
                cards_of_rarity = [c for c in cards_of_rarity if keyword.strip().lower() in c["name"].lower()]
            if not cards_of_rarity:
                st.info("沒有符合條件的球員。")
                continue
            # 已擁有的排前面，其餘顯示為未解鎖，避免動態卡池過大時難以找到自己的卡
            cards_of_rarity.sort(key=lambda c: c["id"] not in owned_ids)
            cols = st.columns(4)
            for i, c in enumerate(cards_of_rarity):
                with cols[i % 4]:
                    if c["id"] in owned_ids:
                        render_card(c)
                    else:
                        render_locked_card()

    st.divider()
    st.markdown("**🖼️ 看板球星**")
    if owned:
        owned_lookup = {c["card_id"]: next(x for x in pool if x["id"] == c["card_id"]) for c in owned if any(x["id"] == c["card_id"] for x in pool)}
        options = {f"{v['name']} ({v['rarity']})": k for k, v in owned_lookup.items()}
        if options:
            sel = st.selectbox("選擇要展示在總覽頁的球星卡", list(options.keys()))
            if st.button("設為看板球星"):
                st.session_state.data["featured_card_id"] = options[sel]
                save_data()
                st.success("已更新看板球星！")
                st.rerun()
        else:
            st.info("目前擁有的卡片在最新卡池中找不到對應資料（可能卡池剛更新），請稍後再試。")
    else:
        st.info("尚未擁有任何卡片，快去完成任務、拆卡包吧！")


# ----------------------------------------------------------------------------
# 頁面：週報分析
# ----------------------------------------------------------------------------

def page_weekly_report():
    st.subheader("週報分析")

    last7 = [(date.today() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    rates = [weighted_completion_rate(d) for d in last7]
    focus_minutes = [st.session_state.data["history"].get(d, {}).get("focus_minutes", 0) for d in last7]

    df = pd.DataFrame({"日期": last7, "達成率(%)": rates, "專注分鐘": focus_minutes})

    col1, col2 = st.columns(2)
    with col1:
        fig = px.bar(df, x="日期", y="達成率(%)", range_y=[0, 100])
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    with col2:
        fig2 = px.bar(df, x="日期", y="專注分鐘")
        fig2.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig2, use_container_width=True)

    st.markdown("**本週摘要**")
    avg_rate = round(sum(rates) / len(rates), 1) if rates else 0
    total_focus = sum(focus_minutes)
    c1, c2 = st.columns(2)
    c1.metric("平均達成率", f"{avg_rate}%")
    c2.metric("總專注時間", f"{total_focus} 分鐘")

    st.dataframe(df, use_container_width=True, hide_index=True)


# ----------------------------------------------------------------------------
# 頁面：設定
# ----------------------------------------------------------------------------

def page_settings():
    st.subheader("設定")

    st.markdown("**MLB 動態卡池狀態**")
    ai_key_present = bool(os.environ.get("OPENAI_API_KEY"))

    use_ai_pref = st.checkbox(
        "🤖 使用 AI 智慧分級（依球員知名度／生涯成就評定 R/SR/SSR，取代排行榜統計分級）",
        value=st.session_state.data.get("use_ai_grading", True),
    )
    if use_ai_pref != st.session_state.data.get("use_ai_grading", True):
        st.session_state.data["use_ai_grading"] = use_ai_pref
        save_data()
        st.session_state.pop("card_pool", None)  # 分級模式改變，下次取用時重新抓取/評分
        st.rerun()

    if use_ai_pref and not ai_key_present:
        st.caption("⚠️ 尚未偵測到 OPENAI_API_KEY，AI 分級目前無法使用，會自動退回 OPS/ERA 排行榜統計分級。")

    pool = get_card_pool()
    is_live = st.session_state.get("card_pool_is_live", False)
    cached_at = st.session_state.get("card_pool_cached_at")
    if is_live:
        cached_str = cached_at.strftime("%Y-%m-%d %H:%M") if cached_at else "剛剛"
        ai_graded = sum(1 for c in pool if isinstance(c, dict) and c.get("graded_by") == "ai")
        mode_str = f"AI 分級（{ai_graded}/{len(pool)} 位由 AI 評定，其餘退回統計分級）" if ai_graded else "OPS/ERA 排行榜統計分級"
        st.success(f"✅ 已連線 MLB 官方 API，卡池共 {len(pool)} 位現役球員（快取於 {cached_str}，每 {CACHE_TTL_HOURS} 小時自動更新）。分級方式：{mode_str}")
    else:
        st.warning(f"⚠️ 無法連線 MLB 官方 API（statsapi.mlb.com），目前使用內建 {len(pool)} 位球員的範例卡池作為備援。")
    if st.button("🔄 立即重新整理球員名冊與分級"):
        with st.spinner("正在向 MLB 官方 API 取得最新球員名冊，並進行分級評分（AI 分級會逐批呼叫，可能需要一些時間）..."):
            refresh_card_pool()
        st.rerun()
    st.caption(
        "AI 分級：送出球員姓名／位置／球隊，讓 AI 依知名度與生涯成就判斷 SSR/SR/R。\n"
        "統計分級備援：依本季 OPS（打者）與 ERA（投手）排行榜，榜首前幾名 → SSR，其餘上榜者 → SR，其餘現役球員 → R。"
    )

    st.divider()
    st.markdown("**AI 評估狀態**")
    if os.environ.get("OPENAI_API_KEY"):
        st.success("已偵測到 OPENAI_API_KEY，新增任務時會呼叫 AI 進行輕重緩急評估。")
    else:
        st.info("未設定 OPENAI_API_KEY，目前使用規則式（關鍵字 + 權重）判斷種子等級。若要啟用 AI 評估，請在執行環境中設定此環境變數。")

    st.divider()
    st.markdown("**資料備份**")
    export_str = json.dumps(st.session_state.data, ensure_ascii=False, indent=2)
    st.download_button("匯出 JSON 備份", data=export_str, file_name="timecraft_backup.json", mime="application/json")

    uploaded = st.file_uploader("匯入 JSON 備份", type=["json"])
    if uploaded is not None:
        try:
            imported = json.load(uploaded)
            for key, val in DEFAULT_DATA.items():
                imported.setdefault(key, json.loads(json.dumps(val)))
            st.session_state.data = imported
            save_data()
            st.success("匯入成功。")
            st.rerun()
        except Exception as e:
            st.error(f"匯入失敗：{e}")

    st.divider()
    st.markdown("**危險區域**")
    if st.button("清空所有資料", type="secondary"):
        st.session_state.data = json.loads(json.dumps(DEFAULT_DATA))
        save_data()
        st.warning("資料已清空。")
        st.rerun()


# ----------------------------------------------------------------------------
# 主程式：側邊選單
# ----------------------------------------------------------------------------

def main():
    st.sidebar.title("🎴 TimeCraft: MLB 卡牌大師")
    page = st.sidebar.radio(
        "選單",
        ["總覽", "任務", "目標 OKR", "專注計時", "卡包", "卡冊", "週報分析", "設定"],
        label_visibility="collapsed",
    )

    pages = {
        "總覽": page_overview,
        "任務": page_tasks,
        "目標 OKR": page_goals,
        "專注計時": page_timer,
        "卡包": page_packs,
        "卡冊": page_album,
        "週報分析": page_weekly_report,
        "設定": page_settings,
    }
    pages[page]()


if __name__ == "__main__":
    main()
