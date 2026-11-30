#!/usr/bin/env python3
"""
Antigravity Live Server & Telemetry Dashboard
Avvia un server HTTP locale leggero con API JSON in tempo reale.
La dashboard interroga /api/stats ogni 3 secondi o al click su 'Aggiorna'.
"""

import os
import sys
import json
import time
import sqlite3
import re
import datetime
import http.server
import socketserver
import webbrowser
from urllib.parse import urlparse, parse_qs
from collections import defaultdict

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 4242
DEMO = "--demo" in sys.argv
DEMO_T = {}
DB_PATH = os.path.expanduser(r"~\.gemini\antigravity\conversation_summaries.db")
BRAIN_DIR = os.path.expanduser(r"~\.gemini\antigravity\brain")
CONVERSATIONS_DIR = os.path.expanduser(r"~\.gemini\antigravity\conversations")

def _parse_iso_local(ts_str):
    """Parsa timestamp ISO (UTC con Z/+00:00 o naive) e restituisce datetime locale naive."""
    if not ts_str:
        return None
    s = str(ts_str).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # Tronca eventuali nanosecondi (>6 cifre decimali) per compatibilità Python <3.11
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt

def parse_transcript(conversation_id, now_dt=None, since_dt=None):
    transcript_path = os.path.join(BRAIN_DIR, conversation_id, ".system_generated", "logs", "transcript.jsonl")
    if not os.path.exists(transcript_path):
        return None
    
    if now_dt is None:
        now_dt = datetime.datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")

    in_tok = 0
    out_tok = 0
    cache_tok = 0
    tool_cnt = 0
    models = set()
    by_day = defaultdict(lambda: {"steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0})
    by_week = defaultdict(lambda: {"steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0})
    by_month = defaultdict(lambda: {"steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0})
    win = {
        "h5": {"in": 0, "out": 0, "cache": 0, "tools": 0, "has_activity": False},
        "today": {"in": 0, "out": 0, "cache": 0, "tools": 0, "has_activity": False},
        "d7": {"in": 0, "out": 0, "cache": 0, "tools": 0, "has_activity": False},
        "since": {"in": 0, "out": 0, "cache": 0, "tools": 0, "has_activity": False},
    }
    has_step_ts = False
    
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                    s_in = data.get("input_tokens") or 0
                    s_out = data.get("output_tokens") or 0
                    s_cache = data.get("cache_read_tokens") or 0
                    in_tok += s_in
                    out_tok += s_out
                    cache_tok += s_cache
                    
                    tcalls = data.get("tool_calls")
                    s_tools = len(tcalls) if tcalls else 0
                    tool_cnt += s_tools

                    ts_raw = data.get("created_at")
                    if ts_raw:
                        try:
                            sdt = _parse_iso_local(ts_raw)
                            if sdt is not None:
                                has_step_ts = True
                                d_key = sdt.strftime("%Y-%m-%d")
                                iso_y, iso_w, _ = sdt.isocalendar()
                                w_key = f"{iso_y}-W{iso_w:02d}"
                                m_key = sdt.strftime("%Y-%m")
                                for bmap, k in ((by_day, d_key), (by_week, w_key), (by_month, m_key)):
                                    b = bmap[k]
                                    b["steps"] += 1
                                    b["tools"] += s_tools
                                    b["in"] += s_in
                                    b["out"] += s_out
                                    b["cache"] += s_cache
                                age = (now_dt - sdt).total_seconds()
                                if age <= 5 * 3600:
                                    win["h5"]["has_activity"] = True
                                    win["h5"]["in"] += s_in
                                    win["h5"]["out"] += s_out
                                    win["h5"]["cache"] += s_cache
                                    win["h5"]["tools"] += s_tools
                                if d_key == today_str:
                                    win["today"]["has_activity"] = True
                                    win["today"]["in"] += s_in
                                    win["today"]["out"] += s_out
                                    win["today"]["cache"] += s_cache
                                    win["today"]["tools"] += s_tools
                                if age <= 7 * 86400:
                                    win["d7"]["has_activity"] = True
                                    win["d7"]["in"] += s_in
                                    win["d7"]["out"] += s_out
                                    win["d7"]["cache"] += s_cache
                                    win["d7"]["tools"] += s_tools
                                if since_dt is not None and sdt >= since_dt:
                                    win["since"]["has_activity"] = True
                                    win["since"]["in"] += s_in
                                    win["since"]["out"] += s_out
                                    win["since"]["cache"] += s_cache
                                    win["since"]["tools"] += s_tools
                        except Exception:
                            pass
                    
                    content = data.get("content", "")
                    if content and "Model Selection" in content:
                        m = re.search(r"Model Selection` from (?:.*?) to (.*?)\.\s*No need", content)
                        cand = m.group(1).strip() if m else ""
                        if not cand:
                            m2 = re.search(r"Model Selection` from .*? to ([^.\n]+)", content)
                            cand = m2.group(1).strip() if m2 else ""
                        if cand and len(cand) > 3 and not cand.startswith("("):
                            models.add(cand)
                    
                    if "model" in data and data["model"]:
                        m_val = str(data["model"]).strip()
                        if len(m_val) > 3 and not m_val.startswith("("):
                            models.add(m_val)
                except Exception:
                    pass
    except Exception:
        return None
                
    return {
        "in_tokens": in_tok,
        "out_tokens": out_tok,
        "cache_tokens": cache_tok,
        "tool_calls": tool_cnt,
        "models": list(models) if models else ["Gemini 3.8 Flash (Default)"],
        "has_step_ts": has_step_ts,
        "by_day": dict(by_day),
        "by_week": dict(by_week),
        "by_month": dict(by_month),
        "windows": win,
    }

def clean_workspace(ws_uri):
    if not ws_uri:
        return "Altro"
    clean = ws_uri.replace('["file:///', '').replace('"]', '').replace('file:///', '').replace('%3A', ':')
    clean = clean.split("/")[-1]
    return clean or "Globale"

def collect_data(limit=250, since_dt=None):
    if DEMO:
        from demo_data import demo_rows
        rows = demo_rows(DEMO_T)
    else:
        if not os.path.exists(DB_PATH):
            return [], {}

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT conversation_id, preview, last_modified_time, workspace_uris, step_count 
            FROM conversation_summaries 
            ORDER BY last_modified_time DESC 
            LIMIT ?;
        """, (limit,))
        rows = cursor.fetchall()
        conn.close()
    
    sessions = []
    active_sessions_count = 0
    archived_sessions_count = 0
    
    totals = {
        "sessions": len(rows),
        "steps": 0,
        "in_tokens": 0,
        "out_tokens": 0,
        "cache_tokens": 0,
        "tool_calls": 0,
        "projects": defaultdict(lambda: {"count": 0, "active": 0, "in": 0, "out": 0, "cache": 0}),
        "models": defaultdict(lambda: {"count": 0, "in": 0, "out": 0}),
        "daily": defaultdict(lambda: {"count": 0, "active": 0, "steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0}),
        "weekly": defaultdict(lambda: {"count": 0, "active": 0, "steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0}),
        "monthly": defaultdict(lambda: {"count": 0, "active": 0, "steps": 0, "tools": 0, "in": 0, "out": 0, "cache": 0}),
        "windows": {
            "h5": {"count": 0, "in": 0, "out": 0, "cache": 0, "tools": 0},
            "today": {"count": 0, "in": 0, "out": 0, "cache": 0, "tools": 0},
            "d7": {"count": 0, "in": 0, "out": 0, "cache": 0, "tools": 0},
            "since": {
                "count": 0, "in": 0, "out": 0, "cache": 0, "tools": 0,
                "by_bucket": {
                    "gemini": {"in": 0, "out": 0},
                    "claude_gpt": {"in": 0, "out": 0},
                },
            },
        },
        "by_bucket": {
            "gemini": {"in": 0, "out": 0, "cache": 0, "tools": 0},
            "claude_gpt": {"in": 0, "out": 0, "cache": 0, "tools": 0},
        },
    }
    now_dt = datetime.datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")
    
    for row in rows:
        cid, title, last_mod, ws_uri, steps = row
        steps = steps or 0
        project = ws_uri if DEMO else clean_workspace(ws_uri)
        
        try:
            dt = _parse_iso_local(last_mod)
            formatted_date = dt.strftime("%Y-%m-%d %H:%M")
            day_key = dt.strftime("%Y-%m-%d")
            iso_year, iso_week, _ = dt.isocalendar()
            week_key = f"{iso_year}-W{iso_week:02d}"
            month_key = dt.strftime("%Y-%m")
            is_today = (day_key == today_str)
            age_sec = (now_dt - dt).total_seconds()
            is_recent_48h = (age_sec <= 48 * 3600)
            is_5h = (age_sec <= 5 * 3600)
            is_7d = (age_sec <= 7 * 86400)
        except Exception:
            formatted_date = str(last_mod)[:16]
            day_key = formatted_date[:10]
            week_key = day_key[:7]
            month_key = day_key[:7]
            is_today = False
            is_recent_48h = False
            is_5h = False
            is_7d = False
            
        t_data = DEMO_T.get(cid) if DEMO else parse_transcript(cid, now_dt, since_dt)
        is_active = t_data is not None
        
        if is_active:
            active_sessions_count += 1
            in_tok = t_data["in_tokens"]
            out_tok = t_data["out_tokens"]
            cache_tok = t_data["cache_tokens"]
            tool_cnt = t_data["tool_calls"]
            model_str = ", ".join(t_data["models"])
            status_label = "VIVA"
        else:
            archived_sessions_count += 1
            in_tok = 0
            out_tok = 0
            cache_tok = 0
            tool_cnt = 0
            model_str = "Archiviata (Compattata)"
            status_label = "ARCHIVIATA"
            
        session_obj = {
            "id": cid,
            "title": title or "Senza Titolo",
            "date": formatted_date,
            "day": day_key,
            "week": week_key,
            "month": month_key,
            "is_today": is_today,
            "is_recent_48h": is_recent_48h,
            "project": project,
            "steps": steps,
            "in_tokens": in_tok,
            "out_tokens": out_tok,
            "cache_tokens": cache_tok,
            "tool_calls": tool_cnt,
            "model": model_str,
            "is_active": is_active,
            "status": status_label
        }
        sessions.append(session_obj)
        
        totals["steps"] += steps
        totals["in_tokens"] += in_tok
        totals["out_tokens"] += out_tok
        totals["cache_tokens"] += cache_tok
        totals["tool_calls"] += tool_cnt
        
        p = totals["projects"][project]
        p["count"] += 1
        if is_active:
            p["active"] += 1
        p["in"] += in_tok
        p["out"] += out_tok
        p["cache"] += cache_tok
        
        if is_active:
            for m in t_data["models"]:
                m_stat = totals["models"][m]
                m_stat["count"] += 1
                m_stat["in"] += in_tok
                m_stat["out"] += out_tok

            m_low = model_str.lower()
            if "claude" in m_low or "gpt" in m_low:
                b_cat = "claude_gpt"
            else:
                b_cat = "gemini"
            bk = totals["by_bucket"][b_cat]
            bk["in"] += in_tok
            bk["out"] += out_tok
            bk["cache"] += cache_tok
            bk["tools"] += tool_cnt

        if is_active and t_data.get("has_step_ts"):
            # Aggregazione esatta per timestamp di ogni singolo step (evita che riaprire/continuare una chat sposti i token di ieri su oggi)
            for bucket_name, src_map in (("daily", t_data["by_day"]), ("weekly", t_data["by_week"]), ("monthly", t_data["by_month"])):
                for b_key, sv in src_map.items():
                    b = totals[bucket_name][b_key]
                    b["count"] += 1
                    b["active"] += 1
                    b["steps"] += sv["steps"]
                    b["tools"] += sv["tools"]
                    b["in"] += sv["in"]
                    b["out"] += sv["out"]
                    b["cache"] += sv["cache"]
            for w_key in ("h5", "today", "d7", "since"):
                sw = t_data["windows"][w_key]
                if sw["has_activity"]:
                    w = totals["windows"][w_key]
                    w["count"] += 1
                    w["in"] += sw["in"]
                    w["out"] += sw["out"]
                    w["cache"] += sw["cache"]
                    w["tools"] += sw["tools"]
                    if w_key == "since":
                        w["by_bucket"][b_cat]["in"] += sw["in"]
                        w["by_bucket"][b_cat]["out"] += sw["out"]
        else:
            for bucket_name, b_key in (("daily", day_key), ("weekly", week_key), ("monthly", month_key)):
                b = totals[bucket_name][b_key]
                b["count"] += 1
                if is_active:
                    b["active"] += 1
                b["steps"] += steps
                b["tools"] += tool_cnt
                b["in"] += in_tok
                b["out"] += out_tok
                b["cache"] += cache_tok

            for w_key, cond in (("h5", is_5h), ("today", is_today), ("d7", is_7d)):
                if cond:
                    w = totals["windows"][w_key]
                    w["count"] += 1
                    w["in"] += in_tok
                    w["out"] += out_tok
                    w["cache"] += cache_tok
                    w["tools"] += tool_cnt

    totals["active_sessions"] = active_sessions_count
    totals["archived_sessions"] = archived_sessions_count
    totals["today_sessions"] = sum(1 for s in sessions if s["is_today"])
    totals["recent48_sessions"] = sum(1 for s in sessions if s["is_recent_48h"])
    totals["unique_projects"] = len(totals["projects"])
    totals["projects"] = dict(totals["projects"])
    totals["models"] = dict(totals["models"])
    totals["daily"] = dict(totals["daily"])
    totals["weekly"] = dict(totals["weekly"])
    totals["monthly"] = dict(totals["monthly"])
        
    return sessions, totals

INDEX_HTML = """<!DOCTYPE html>
<html lang="it" class="dark">
<head>
  <meta charset="UTF-8">
  <title>Antigravity Live Intelligence Dashboard</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <script src="https://cdn.tailwindcss.com"></script>
  <script>
    tailwind.config = {
      darkMode: 'class',
      theme: {
        extend: {
          colors: {
            brand: '#6366f1',
            darkbg: '#0b0f19',
            darkcard: '#1e293b',
            darkborder: '#334155'
          }
        }
      }
    }
  </script>
  <style>
    body { background-color: #0b0f19; color: #f1f5f9; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }
    .glow { box-shadow: 0 0 25px rgba(99, 102, 241, 0.15); }
    ::-webkit-scrollbar { width: 8px; height: 8px; }
    ::-webkit-scrollbar-track { background: #0b0f19; }
    ::-webkit-scrollbar-thumb { background: #334155; border-radius: 4px; }
    ::-webkit-scrollbar-thumb:hover { background: #475569; }
  </style>
</head>
<body class="p-6 max-w-[1440px] mx-auto min-h-screen">
  
  <!-- Header -->
  <div class="flex flex-col md:flex-row justify-between items-start md:items-center pb-6 border-b border-darkborder mb-8 gap-4">
    <div>
      <div class="flex items-center gap-3">
        <span class="text-3xl">⚡</span>
        <h1 class="text-2xl font-bold bg-gradient-to-r from-indigo-400 to-purple-400 bg-clip-text text-transparent">Antigravity Live Intelligence</h1>
      </div>
      <p class="text-slate-400 text-sm mt-1">Monitoraggio live del Brain locale &bull; Aggiornamento automatico ogni 3 secondi</p>
    </div>
    <div class="flex items-center gap-3">
      <span id="liveBadge" class="px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-950 text-emerald-400 border border-emerald-800 flex items-center gap-2">
        <span class="w-2 h-2 rounded-full bg-emerald-400 animate-ping"></span> <span id="liveStatusText">LIVE ATTIVO</span>
      </span>
      <a href="/flow" class="px-3 py-2 bg-rose-600/90 hover:bg-rose-500 text-white rounded-lg text-xs font-bold transition shadow-lg shadow-rose-600/25 flex items-center gap-1.5">⚡ Live Flow</a>
      <button id="langBtn" onclick="toggleLang()" title="Language / Lingua" class="px-3 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-darkborder rounded-lg text-xs font-bold transition">IT | EN</button>
      <button onclick="fetchData()" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-sm font-medium transition shadow-lg shadow-indigo-600/30 flex items-center gap-2">
        <svg id="refreshIcon" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"></path></svg>
        Aggiorna Ora
      </button>
    </div>
  </div>

  <!-- KPI Cards -->
  <div class="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4 mb-8">
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider">Sessioni Totali</div>
      <div id="kpiSessions" class="text-2xl font-bold text-white mt-1">-</div>
      <div id="kpiSessionsSub" class="text-xs text-slate-400 mt-1">-</div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider">Tool Calls</div>
      <div id="kpiToolCalls" class="text-2xl font-bold text-indigo-400 mt-1">-</div>
      <div id="kpiToolCallsSub" class="text-xs text-slate-400 mt-1">-</div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider">Input Tokens</div>
      <div id="kpiInTokens" class="text-2xl font-bold text-blue-400 mt-1">-</div>
      <div id="kpiInTokensSub" class="text-xs text-slate-400 mt-1">-</div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider">Output Tokens</div>
      <div id="kpiOutTokens" class="text-2xl font-bold text-purple-400 mt-1">-</div>
      <div id="kpiOutTokensSub" class="text-xs text-slate-400 mt-1">-</div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider text-emerald-400">Prompt Cache Read</div>
      <div id="kpiCacheTokens" class="text-2xl font-bold text-emerald-400 mt-1">-</div>
      <div class="text-xs text-slate-400 mt-1">risparmiati da cache</div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl p-4 glow">
      <div class="text-xs font-medium text-slate-400 uppercase tracking-wider">Progetti Attivi</div>
      <div id="kpiProjects" class="text-2xl font-bold text-amber-400 mt-1">-</div>
      <div class="text-xs text-slate-400 mt-1">workspace rilevati</div>
    </div>
  </div>

  <!-- Finestre Consumi Reali (Contatore da Reset / Oggi / 7 Giorni) -->
  <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
    <div class="bg-darkcard border border-emerald-900/60 rounded-xl px-4 py-3 flex flex-col justify-between gap-2">
      <div class="flex items-center justify-between gap-2">
        <div>
          <div class="flex items-center gap-2">
            <span class="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">Contatore da Reset</span>
            <button onclick="resetDeltaCounter()" class="px-2 py-0.5 rounded bg-emerald-950 hover:bg-emerald-900 text-emerald-300 border border-emerald-700 text-[10px] font-semibold transition cursor-pointer">Reset Ora</button>
          </div>
          <div id="winDeltaMeta" class="text-[11px] text-slate-400 mt-0.5">-</div>
        </div>
        <div class="text-right font-mono">
          <div id="winDeltaInOut" class="text-xs font-bold text-slate-100">-</div>
          <div id="winDeltaCache" class="text-[10px] text-emerald-400">-</div>
        </div>
      </div>
      <div id="winDeltaBuckets" class="grid grid-cols-2 gap-1.5 pt-1.5 border-t border-slate-800 text-[10px] font-mono"></div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl px-4 py-3 flex items-center justify-between">
      <div>
        <div class="text-[11px] font-semibold uppercase tracking-wider text-blue-400">Consumo Oggi</div>
        <div id="winTodayMeta" class="text-xs text-slate-400 mt-0.5">-</div>
      </div>
      <div class="text-right font-mono">
        <div id="winTodayInOut" class="text-sm font-bold text-slate-100">-</div>
        <div id="winTodayCache" class="text-[11px] text-emerald-400">-</div>
      </div>
    </div>
    <div class="bg-darkcard border border-darkborder rounded-xl px-4 py-3 flex items-center justify-between">
      <div>
        <div class="text-[11px] font-semibold uppercase tracking-wider text-purple-400">Ultimi 7 Giorni</div>
        <div id="win7dMeta" class="text-xs text-slate-400 mt-0.5">-</div>
      </div>
      <div class="text-right font-mono">
        <div id="win7dInOut" class="text-sm font-bold text-slate-100">-</div>
        <div id="win7dCache" class="text-[11px] text-emerald-400">-</div>
      </div>
    </div>
  </div>

  <!-- 1. Tabella Dettaglio Sessioni (Subito in alto, a tutta larghezza) -->
  <div class="bg-darkcard border border-darkborder rounded-xl p-5 glow mb-8">
    <div class="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4 mb-4">
      <div>
        <h2 class="text-lg font-semibold text-slate-200 flex items-center gap-2">
          <span>📋</span> Sessioni & Consumi Live
        </h2>
        <p class="text-xs text-slate-400 mt-0.5">Vista predefinita su Oggi &bull; Filtra per periodo, stato o cerca per titolo/progetto</p>
      </div>
      
      <div class="flex flex-wrap items-center gap-2">
        <div class="inline-flex flex-wrap rounded-lg bg-slate-900 p-1 border border-darkborder text-xs gap-1">
          <button id="btn-today" onclick="setFilter('today')" class="filter-btn px-3 py-1 rounded-md font-medium bg-indigo-600 text-white transition">Oggi (<span id="countToday">-</span>)</button>
          <button id="btn-recent48" onclick="setFilter('recent48')" class="filter-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">48h (<span id="countRecent48">-</span>)</button>
          <button id="btn-active" onclick="setFilter('active')" class="filter-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">Attive (<span id="countActive">-</span>)</button>
          <button id="btn-all" onclick="setFilter('all')" class="filter-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">Tutte (<span id="countAll">-</span>)</button>
          <button id="btn-archived" onclick="setFilter('archived')" class="filter-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">Archivio (<span id="countArchived">-</span>)</button>
        </div>
        <input type="text" id="searchInput" onkeyup="renderTable()" placeholder="Cerca titolo, progetto..." 
               class="px-3 py-1.5 bg-slate-900 border border-darkborder rounded-lg text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 w-48 md:w-60 transition">
      </div>
    </div>

    <div class="rounded-lg border border-darkborder max-h-[480px] overflow-y-auto overflow-x-auto">
      <table class="w-full text-left text-xs border-collapse">
        <thead class="bg-slate-900 text-slate-400 uppercase font-semibold text-[11px] sticky top-0 z-10 border-b border-darkborder shadow-sm">
          <tr>
            <th class="py-2.5 px-3 w-20">Stato</th>
            <th class="py-2.5 px-2.5 w-32">Data/Ora</th>
            <th class="py-2.5 px-3">Titolo Sessione</th>
            <th class="py-2.5 px-2.5 w-28">Progetto</th>
            <th class="py-2.5 px-2.5">Modello</th>
            <th class="py-2.5 px-2 text-right w-14">Step</th>
            <th class="py-2.5 px-2 text-right w-14">Tools</th>
            <th class="py-2.5 px-2.5 text-right w-24">Input</th>
            <th class="py-2.5 px-2.5 text-right w-24">Output</th>
            <th class="py-2.5 px-3 text-right w-28">Cache Read</th>
            <th class="py-2.5 px-2 text-center w-16">MD</th>
          </tr>
        </thead>
        <tbody id="sessionsTbody" class="divide-y divide-darkborder text-slate-300"></tbody>
      </table>
    </div>
  </div>

  <!-- 2. Consumi Token per Periodo (Giorni / Settimane / Mesi) -->
  <div class="bg-darkcard border border-darkborder rounded-xl p-5 glow mb-8">
    <div class="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 mb-4">
      <div>
        <h2 class="text-base font-semibold text-slate-200 flex items-center gap-2">
          <span>📊</span> Consumi Token per Periodo
        </h2>
        <p class="text-xs text-slate-400 mt-0.5">Aggregazione Input, Output, Cache Read e sessioni nel tempo</p>
      </div>
      <div class="inline-flex rounded-lg bg-slate-900 p-1 border border-darkborder text-xs gap-1">
        <button id="period-daily" onclick="setPeriod('daily')" class="period-btn px-3 py-1 rounded-md font-medium bg-indigo-600 text-white transition">Giorni</button>
        <button id="period-weekly" onclick="setPeriod('weekly')" class="period-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">Settimane</button>
        <button id="period-monthly" onclick="setPeriod('monthly')" class="period-btn px-3 py-1 rounded-md font-medium text-slate-300 hover:text-white transition">Mesi</button>
      </div>
    </div>
    <div class="rounded-lg border border-darkborder max-h-[300px] overflow-y-auto overflow-x-auto">
      <table class="w-full text-left text-xs border-collapse">
        <thead class="bg-slate-900 text-slate-400 uppercase font-semibold text-[11px] sticky top-0 z-10 border-b border-darkborder">
          <tr>
            <th class="py-2.5 px-4">Periodo</th>
            <th class="py-2.5 px-3 text-right">Sessioni</th>
            <th class="py-2.5 px-3 text-right">Step</th>
            <th class="py-2.5 px-3 text-right">Tools</th>
            <th class="py-2.5 px-3 text-right">Input Tok</th>
            <th class="py-2.5 px-3 text-right">Output Tok</th>
            <th class="py-2.5 px-4 text-right">Cache Read</th>
            <th class="py-2.5 px-4 w-48">Volume Input</th>
            <th class="py-2.5 px-3 text-right w-20">Export</th>
          </tr>
        </thead>
        <tbody id="periodTbody" class="divide-y divide-darkborder text-slate-300"></tbody>
      </table>
    </div>
  </div>

  <!-- 3. Distribuzione Progetti e Modelli -->
  <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
    <!-- Progetti -->
    <div class="bg-darkcard border border-darkborder rounded-xl p-5 glow">
      <div class="flex justify-between items-center mb-4">
        <h2 class="text-base font-semibold text-slate-200 flex items-center gap-2">
          <span>📁</span> Sessioni per Progetto
        </h2>
        <span class="text-xs text-slate-400">Tutti i workspace</span>
      </div>
      <div id="projectsList" class="space-y-3 max-h-[300px] overflow-y-auto pr-1"></div>
    </div>

    <!-- Modelli AI -->
    <div class="bg-darkcard border border-darkborder rounded-xl p-5 glow">
      <div class="flex justify-between items-center mb-2">
        <h2 class="text-base font-semibold text-slate-200 flex items-center gap-2">
          <span>🧠</span> Modelli AI (Sessioni Recenti & Telemetria Attiva)
        </h2>
        <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-purple-950 text-purple-300 border border-purple-800">100% Modelli Reali</span>
      </div>
      <p class="text-xs text-slate-400 mb-4">Ripartizione precisa dei modelli rilevati nei prompt vivi di Antigravity:</p>
      <div id="modelsList" class="space-y-3.5 max-h-[260px] overflow-y-auto pr-1"></div>
      <div id="archivedNote" class="mt-4 pt-3 border-t border-darkborder text-xs text-slate-500 flex justify-between items-center"></div>
    </div>
  </div>

  <script>
    const EN = {
      "Monitoraggio live del Brain locale • Aggiornamento automatico ogni 3 secondi": "Live monitoring of the local Brain • Auto-refresh every 3 seconds",
      "LIVE ATTIVO": "LIVE",
      "Aggiorna Ora": "Refresh Now",
      "Sessioni Totali": "Total Sessions",
      "risparmiati da cache": "saved by cache",
      "Progetti Attivi": "Active Projects",
      "workspace rilevati": "workspaces detected",
      "Contatore da Reset": "Counter Since Reset",
      "Reset Ora": "Reset Now",
      "Consumo Oggi": "Usage Today",
      "Ultimi 7 Giorni": "Last 7 Days",
      "Sessioni & Consumi Live": "Live Sessions & Usage",
      "Vista predefinita su Oggi • Filtra per periodo, stato o cerca per titolo/progetto": "Default view: Today • Filter by period, status or search by title/project",
      "Oggi (": "Today (",
      "Attive (": "Active (",
      "Tutte (": "All (",
      "Archivio (": "Archive (",
      "Stato": "Status",
      "Data/Ora": "Date/Time",
      "Titolo Sessione": "Session Title",
      "Progetto": "Project",
      "Modello": "Model",
      "Consumi Token per Periodo": "Token Usage by Period",
      "Aggregazione Input, Output, Cache Read e sessioni nel tempo": "Input, Output, Cache Read and sessions over time",
      "Giorni": "Days",
      "Settimane": "Weeks",
      "Mesi": "Months",
      "Periodo": "Period",
      "Sessioni": "Sessions",
      "Sessioni per Progetto": "Sessions by Project",
      "Tutti i workspace": "All workspaces",
      "Modelli AI (Sessioni Recenti & Telemetria Attiva)": "AI Models (Recent Sessions & Live Telemetry)",
      "100% Modelli Reali": "100% Real Models",
      "Ripartizione precisa dei modelli rilevati nei prompt vivi di Antigravity:": "Exact breakdown of models detected in live Antigravity prompts:",
      "Cerca titolo, progetto...": "Search title, project...",
      "Dal": "Since",
      "attive": "active",
      "arch.": "arch.",
      "step totali": "total steps",
      "token inviati": "tokens sent",
      "generati": "generated",
      "sess.": "sess.",
      "storico": "history",
      "vive": "live",
      "sessioni": "sessions",
      "VIVA": "LIVE",
      "ARCH.": "ARCH.",
      "Compattata": "Compacted",
      "Nessun dato nel periodo": "No data for this period",
      "Nessuna sessione trovata per questo filtro": "No sessions found for this filter",
      "Sessioni storiche compattate da Antigravity:": "Historical sessions compacted by Antigravity:",
      "Salva conversazione pulita in Markdown": "Save clean conversation as Markdown",
      "Scarica tutte le chat pulite del periodo": "Download all clean chats for this period",
      "Scarica tutte le chat pulite del progetto": "Download all clean chats for this project"
    };
    let lang = localStorage.getItem("agy_lang") || ((navigator.language || "en").toLowerCase().startsWith("it") ? "it" : "en");
    const t = s => (lang === "en" && EN[s]) || s;

    function applyLang() {
      document.documentElement.lang = lang;
      document.getElementById("langBtn").innerHTML = lang === "it" ? "<b>IT</b> | EN" : "IT | <b>EN</b>";
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let n;
      while ((n = w.nextNode())) {
        if (n.parentElement.closest("script,#langBtn")) continue;
        if (n.__it === undefined) {
          const k = n.nodeValue.trim();
          if (!EN[k]) continue;
          n.__it = k;
        }
        const v = n.nodeValue;
        const lead = v.slice(0, v.length - v.trimStart().length), trail = v.slice(v.trimEnd().length);
        n.nodeValue = lead + t(n.__it) + trail;
      }
      const si = document.getElementById("searchInput");
      si.placeholder = t("Cerca titolo, progetto...");
    }

    function toggleLang() {
      lang = lang === "it" ? "en" : "it";
      localStorage.setItem("agy_lang", lang);
      applyLang();
      fetchData();
    }

    let currentFilter = 'today';
    let currentPeriod = 'daily';
    let allSessions = [];
    let latestTotals = {};
    let isFetching = false;

    function formatNumber(num) {
      return (num || 0).toLocaleString();
    }

    function formatTokens(num) {
      if (!num || num === 0) return "0";
      if (num >= 1000000) return (num / 1000000).toFixed(2) + "M";
      if (num >= 1000) return (num / 1000).toFixed(1) + "k";
      return num.toLocaleString();
    }

    const DELTA_KEY = "agy_delta_since_v3";

    function getDeltaSince() {
      try {
        const raw = localStorage.getItem(DELTA_KEY);
        if (raw) {
          const ts = parseInt(raw, 10);
          if (!isNaN(ts) && ts > 0) return ts;
        }
        // Migra eventuale timestamp dal vecchio formato v2
        const oldRaw = localStorage.getItem("agy_delta_baseline_v2");
        if (oldRaw) {
          const oldObj = JSON.parse(oldRaw);
          if (oldObj && typeof oldObj.ts === "number") {
            localStorage.setItem(DELTA_KEY, String(oldObj.ts));
            return oldObj.ts;
          }
        }
      } catch {}
      const now = Date.now();
      try { localStorage.setItem(DELTA_KEY, String(now)); } catch {}
      return now;
    }

    function resetDeltaCounter() {
      try { localStorage.setItem(DELTA_KEY, String(Date.now())); } catch {}
      fetchData();
    }

    function renderDeltaCounter() {
      if (!latestTotals || !latestTotals.windows) return;
      const sinceTs = getDeltaSince();
      const s = latestTotals.windows.since || { in: 0, out: 0, cache: 0, tools: 0, by_bucket: {} };
      const sinceStr = new Date(sinceTs).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

      document.getElementById("winDeltaMeta").textContent = `${t('Dal')} ${sinceStr} • +${formatNumber(s.tools || 0)} tools`;
      document.getElementById("winDeltaInOut").textContent = `+${formatTokens(s.in || 0)} in / +${formatTokens(s.out || 0)} out`;
      document.getElementById("winDeltaCache").textContent = `+cache ${formatTokens(s.cache || 0)}`;

      const curB = s.by_bucket || {};
      const defs = [
        { k: "gemini", label: "Gemini", color: "text-blue-400" },
        { k: "claude_gpt", label: "Claude/GPT", color: "text-purple-400" }
      ];
      document.getElementById("winDeltaBuckets").innerHTML = defs.map(d => {
        const c = curB[d.k] || { in: 0, out: 0 };
        return `<div class="bg-slate-900/70 rounded px-2 py-1"><div class="${d.color} font-semibold">${d.label}</div><div class="text-slate-300">+${formatTokens(c.in || 0)} / +${formatTokens(c.out || 0)}</div></div>`;
      }).join("");
    }

    function setFilter(filter) {
      currentFilter = filter;
      document.querySelectorAll('.filter-btn').forEach(b => {
        b.classList.remove('bg-indigo-600', 'text-white');
        b.classList.add('text-slate-300');
      });
      const activeBtn = document.getElementById('btn-' + filter);
      if (activeBtn) {
        activeBtn.classList.add('bg-indigo-600', 'text-white');
        activeBtn.classList.remove('text-slate-300');
      }
      renderTable();
    }

    function setPeriod(period) {
      currentPeriod = period;
      document.querySelectorAll('.period-btn').forEach(b => {
        b.classList.remove('bg-indigo-600', 'text-white');
        b.classList.add('text-slate-300');
      });
      const activeBtn = document.getElementById('period-' + period);
      if (activeBtn) {
        activeBtn.classList.add('bg-indigo-600', 'text-white');
        activeBtn.classList.remove('text-slate-300');
      }
      renderPeriods();
    }

    function renderPeriods() {
      const tbody = document.getElementById("periodTbody");
      const mapObj = latestTotals[currentPeriod] || {};
      const entries = Object.entries(mapObj).sort((a, b) => b[0].localeCompare(a[0]));
      const maxIn = entries.reduce((mx, cur) => Math.max(mx, cur[1].in || 0), 1);

      let html = "";
      entries.forEach(([label, stat]) => {
        const pct = Math.max(2, (((stat.in || 0) / maxIn) * 100)).toFixed(1);
        html += `
          <tr class="hover:bg-slate-800/40 transition">
            <td class="py-2.5 px-4 font-mono font-semibold text-slate-200 whitespace-nowrap">${label}</td>
            <td class="py-2.5 px-3 text-right font-mono text-slate-300">${stat.count} <span class="text-emerald-400 text-[10px]">(${stat.active} ${t('vive')})</span></td>
            <td class="py-2.5 px-3 text-right font-mono text-slate-400">${formatNumber(stat.steps)}</td>
            <td class="py-2.5 px-3 text-right font-mono text-indigo-400">${formatNumber(stat.tools)}</td>
            <td class="py-2.5 px-3 text-right font-mono text-blue-400">${formatTokens(stat.in)}</td>
            <td class="py-2.5 px-3 text-right font-mono text-purple-400">${formatTokens(stat.out)}</td>
            <td class="py-2.5 px-4 text-right font-mono text-emerald-400">${formatTokens(stat.cache)}</td>
            <td class="py-2.5 px-4">
              <div class="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                <div class="bg-blue-500 h-1.5 rounded-full" style="width: ${pct}%"></div>
              </div>
            </td>
            <td class="py-2.5 px-3 text-right whitespace-nowrap">
              ${stat.active > 0
                ? `<a href="/api/export-md?period=${encodeURIComponent(currentPeriod)}&key=${encodeURIComponent(label)}" download title="${t('Scarica tutte le chat pulite del periodo')}" class="px-2 py-1 rounded bg-slate-800 hover:bg-indigo-600 text-indigo-300 hover:text-white border border-slate-700 hover:border-indigo-500 text-[10px] font-semibold transition">⬇ MD</a>`
                : '<span class="text-slate-600">-</span>'}
            </td>
          </tr>
        `;
      });
      tbody.innerHTML = html || '<tr><td colspan="9" class="py-6 text-center text-slate-500">' + t('Nessun dato nel periodo') + '</td></tr>';
    }

    function renderTable() {
      const input = document.getElementById("searchInput");
      const textFilter = (input.value || "").toLowerCase();
      const tbody = document.getElementById("sessionsTbody");
      
      let html = "";
      allSessions.forEach(s => {
        const typeMatch = (currentFilter === 'all') ||
                          (currentFilter === 'today' && s.is_today) ||
                          (currentFilter === 'recent48' && s.is_recent_48h) ||
                          (currentFilter === 'active' && s.is_active) ||
                          (currentFilter === 'archived' && !s.is_active);
        
        const fullText = (s.title + " " + s.project + " " + s.model + " " + s.status).toLowerCase();
        const searchMatch = fullText.indexOf(textFilter) > -1;

        if (typeMatch && searchMatch) {
          const in_fmt = s.in_tokens > 0 ? formatNumber(s.in_tokens) : "-";
          const out_fmt = s.out_tokens > 0 ? formatNumber(s.out_tokens) : "-";
          const cache_fmt = s.cache_tokens > 0 ? formatNumber(s.cache_tokens) : "-";

          let badgeHtml, modelHtml;
          if (s.is_active) {
            badgeHtml = '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-950 text-emerald-400 border border-emerald-800">' + t('VIVA') + '</span>';
            modelHtml = `<span class="font-medium text-purple-400 block max-w-[200px] truncate" title="${s.model}">${s.model}</span>`;
          } else {
            badgeHtml = '<span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700">' + t('ARCH.') + '</span>';
            modelHtml = '<span class="text-slate-500 italic whitespace-nowrap">' + t('Compattata') + '</span>';
          }

          html += `
            <tr class="hover:bg-slate-800/40 transition">
              <td class="py-2 px-3 whitespace-nowrap">${badgeHtml}</td>
              <td class="py-2 px-2.5 font-mono text-slate-400 whitespace-nowrap">${s.date}</td>
              <td class="py-2 px-3 font-semibold text-slate-200 max-w-[280px] truncate" title="${s.title}">${s.title}</td>
              <td class="py-2 px-2.5"><span class="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 whitespace-nowrap">${s.project}</span></td>
              <td class="py-2 px-2.5">${modelHtml}</td>
              <td class="py-2 px-2 text-right font-mono text-slate-400">${s.steps}</td>
              <td class="py-2 px-2 text-right font-mono text-indigo-400">${s.tool_calls}</td>
              <td class="py-2 px-2.5 text-right font-mono text-blue-400">${in_fmt}</td>
              <td class="py-2 px-2.5 text-right font-mono text-purple-400">${out_fmt}</td>
              <td class="py-2 px-3 text-right font-mono text-emerald-400">${cache_fmt}</td>
              <td class="py-2 px-2 text-center whitespace-nowrap">${s.is_active
                ? `<a href="/api/export-md?id=${encodeURIComponent(s.id)}" download title="${t('Salva conversazione pulita in Markdown')}" class="px-2 py-0.5 rounded bg-indigo-950/80 hover:bg-indigo-600 text-indigo-300 hover:text-white border border-indigo-800/80 text-[10px] font-bold transition">⬇ MD</a>`
                : '<span class="text-slate-600">-</span>'}</td>
            </tr>
          `;
        }
      });
      tbody.innerHTML = html || '<tr><td colspan="11" class="py-6 text-center text-slate-500">' + t('Nessuna sessione trovata per questo filtro') + '</td></tr>';
    }

    async function fetchData() {
      if (isFetching) return;
      isFetching = true;
      const icon = document.getElementById("refreshIcon");
      if (icon) icon.classList.add("animate-spin");

      try {
        const res = await fetch("/api/stats?t=" + Date.now() + "&since=" + getDeltaSince());
        if (!res.ok) throw new Error("Errore API");
        const data = await res.json();
        
        allSessions = data.sessions;
        const totals = data.totals;
        latestTotals = totals;

        // KPI
        document.getElementById("kpiSessions").textContent = totals.sessions;
        document.getElementById("kpiSessionsSub").textContent = `${totals.active_sessions} ${t('attive')} • ${totals.archived_sessions} ${t('arch.')}`;
        document.getElementById("kpiToolCalls").textContent = formatNumber(totals.tool_calls);
        document.getElementById("kpiToolCallsSub").textContent = `${formatNumber(totals.steps)} ${t('step totali')}`;
        document.getElementById("kpiInTokens").textContent = formatTokens(totals.in_tokens);
        document.getElementById("kpiInTokensSub").textContent = `${formatNumber(totals.in_tokens)} ${t('token inviati')}`;
        document.getElementById("kpiOutTokens").textContent = formatTokens(totals.out_tokens);
        document.getElementById("kpiOutTokensSub").textContent = `${formatNumber(totals.out_tokens)} ${t('generati')}`;
        document.getElementById("kpiCacheTokens").textContent = formatTokens(totals.cache_tokens);
        document.getElementById("kpiProjects").textContent = totals.unique_projects;

        // Contatore da Reset (localStorage) + Oggi / 7d
        const w = totals.windows || {};
        const renderWin = (prefix, obj) => {
          const o = obj || { count: 0, tools: 0, in: 0, out: 0, cache: 0 };
          document.getElementById(prefix + "Meta").textContent = `${o.count} ${t('sess.')} • ${formatNumber(o.tools)} tools`;
          document.getElementById(prefix + "InOut").textContent = `${formatTokens(o.in)} in / ${formatTokens(o.out)} out`;
          document.getElementById(prefix + "Cache").textContent = `cache ${formatTokens(o.cache)}`;
        };
        renderDeltaCounter();
        renderWin("winToday", w.today);
        renderWin("win7d", w.d7);

        document.getElementById("countToday").textContent = totals.today_sessions;
        document.getElementById("countRecent48").textContent = totals.recent48_sessions;
        document.getElementById("countAll").textContent = totals.sessions;
        document.getElementById("countActive").textContent = totals.active_sessions;
        document.getElementById("countArchived").textContent = totals.archived_sessions;

        // Progetti
        const projSorted = Object.entries(totals.projects).sort((a,b) => b[1].count - a[1].count);
        let projHtml = "";
        const maxProjCount = projSorted.length > 0 ? projSorted[0][1].count : 1;
        projSorted.forEach(([pName, pStat]) => {
          const pct = ((pStat.count / maxProjCount) * 100).toFixed(1);
          const inFmt = pStat.in > 0 ? `${formatTokens(pStat.in)} in-tok` : t('storico');
          const mdBtn = pStat.active > 0
            ? `<a href="/api/export-md?project=${encodeURIComponent(pName)}" download title="${t('Scarica tutte le chat pulite del progetto')}" class="ml-1.5 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-indigo-600 text-indigo-300 hover:text-white border border-slate-700 hover:border-indigo-500 text-[10px] font-semibold transition">⬇ MD</a>`
            : '';
          projHtml += `
            <div>
              <div class="flex justify-between items-center text-xs mb-1">
                <span class="font-medium text-slate-300">${pName}</span>
                <span class="text-slate-400 flex items-center">${pStat.count} ${t('sess.')} • ${inFmt}${mdBtn}</span>
              </div>
              <div class="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                <div class="bg-indigo-500 h-1.5 rounded-full" style="width: ${pct}%"></div>
              </div>
            </div>
          `;
        });
        document.getElementById("projectsList").innerHTML = projHtml;

        // Modelli
        const modSorted = Object.entries(totals.models).sort((a,b) => b[1].count - a[1].count);
        const totalModPrompts = modSorted.reduce((acc, cur) => acc + cur[1].count, 0) || 1;
        let modHtml = "";
        modSorted.forEach(([mName, mStat]) => {
          const share = ((mStat.count / totalModPrompts) * 100).toFixed(1);
          modHtml += `
            <div>
              <div class="flex justify-between text-xs mb-1">
                <span class="font-medium text-purple-300">${mName}</span>
                <span class="text-slate-400">${mStat.count} ${t('sessioni')} (${share}%)</span>
              </div>
              <div class="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                <div class="bg-purple-500 h-1.5 rounded-full" style="width: ${share}%"></div>
              </div>
            </div>
          `;
        });
        document.getElementById("modelsList").innerHTML = modHtml;
        document.getElementById("archivedNote").innerHTML = `
          <span>📦 ${t('Sessioni storiche compattate da Antigravity:')}</span>
          <span class="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 font-mono">${totals.archived_sessions} ${t('sessioni')}</span>
        `;

        renderTable();
        renderPeriods();
      } catch (e) {
        console.error("Poll error:", e);
      } finally {
        isFetching = false;
        if (icon) icon.classList.remove("animate-spin");
      }
    }

    // Polling automatico ogni 3 secondi
    applyLang();
    fetchData();
    setInterval(fetchData, 3000);
  </script>
</body>
</html>
"""

def _get_recent_transcripts(limit=5):
    files = []
    if not os.path.isdir(BRAIN_DIR):
        return files
    try:
        for entry in os.scandir(BRAIN_DIR):
            if not entry.is_dir():
                continue
            p = os.path.join(entry.path, ".system_generated", "logs", "transcript.jsonl")
            if os.path.isfile(p):
                try:
                    files.append((os.path.getmtime(p), entry.name, p))
                except OSError:
                    pass
    except OSError:
        pass
    files.sort(key=lambda x: x[0], reverse=True)
    return [(sid, p) for _, sid, p in files[:limit]]

def _parse_transcript_line_to_events(session_id, raw_line):
    events = []
    try:
        data = json.loads(raw_line)
    except Exception:
        return events
    etype = data.get("type", "")
    if etype == "USER_INPUT":
        events.append({"type": "user_input", "session": session_id})
    elif etype == "PLANNER_RESPONSE":
        tcalls = data.get("tool_calls") or []
        events.append({
            "type": "model_turn",
            "session": session_id,
            "model": data.get("model", ""),
            "input_tokens": data.get("input_tokens", 0),
            "output_tokens": data.get("output_tokens", 0),
            "cache_tokens": data.get("cache_read_tokens", 0),
            "has_tools": len(tcalls) > 0,
        })
        for tc in tcalls:
            if isinstance(tc, dict) and tc.get("name"):
                events.append({
                    "type": "tool_call",
                    "session": session_id,
                    "tool": tc.get("name"),
                })
    elif etype == "GENERIC" and data.get("source") == "MODEL":
        events.append({
            "type": "tool_result",
            "session": session_id,
            "tool": "tool",
        })
    return events

def _safe_slug(text, fallback="session"):
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (text or "").strip().lower()).strip("-")
    return (s[:48] or fallback)

def _clean_user_text(raw):
    if not raw:
        return ""
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", raw, flags=re.DOTALL)
    if m:
        return m.group(1).strip()
    cleaned = re.sub(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", "", raw, flags=re.DOTALL)
    cleaned = re.sub(r"<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<SYSTEM_MESSAGE>.*?</SYSTEM_MESSAGE>", "", cleaned, flags=re.DOTALL)
    return cleaned.strip()

def _extract_transcript_turns(conversation_id):
    if DEMO:
        return [
            ("user", "10:00", "Demo prompt: summarize today's workspace progress."),
            ("assistant", "10:00", "Demo response: all services are running smoothly with 0 errors."),
        ]
    if not conversation_id or not re.fullmatch(r"[a-zA-Z0-9_-]{4,128}", conversation_id):
        return None
    logs_dir = os.path.join(BRAIN_DIR, conversation_id, ".system_generated", "logs")
    full_path = os.path.join(logs_dir, "transcript_full.jsonl")
    compact_path = os.path.join(logs_dir, "transcript.jsonl")
    transcript_path = full_path if os.path.isfile(full_path) else compact_path
    if not os.path.isfile(transcript_path):
        return None

    turns = []
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                etype = data.get("type", "")
                ts = str(data.get("created_at", ""))[11:16]
                if etype == "USER_INPUT":
                    txt = _clean_user_text(data.get("content", ""))
                    if txt:
                        turns.append(("user", ts, txt))
                elif etype == "PLANNER_RESPONSE":
                    txt = (data.get("content") or "").strip()
                    if txt:
                        turns.append(("assistant", ts, txt))
    except OSError:
        return None
    return turns

def build_session_markdown(session_meta, include_frontmatter=True):
    cid = session_meta["id"]
    turns = _extract_transcript_turns(cid)
    if turns is None:
        return None

    title = (session_meta.get("title") or "Untitled Session").replace("\n", " ").strip()
    date_str = session_meta.get("date") or ""
    project = session_meta.get("project") or ""
    model = session_meta.get("model") or ""

    parts = []
    if include_frontmatter:
        safe_title = title.replace('"', '\\"')
        parts.append(
            f"---\n"
            f"id: {cid}\n"
            f"title: \"{safe_title}\"\n"
            f"date: \"{date_str}\"\n"
            f"project: \"{project}\"\n"
            f"model: \"{model}\"\n"
            f"turns: {len(turns)}\n"
            f"---\n"
        )
    parts.append(f"# {title}\n")
    parts.append(f"> **Date:** {date_str} | **Project:** `{project}` | **Model:** `{model}` | **ID:** `{cid}`\n")

    if not turns:
        parts.append("_No clean dialogue turns found in this transcript._\n")
    else:
        for role, ts, text in turns:
            who = "👤 User" if role == "user" else "🤖 Assistant"
            ts_badge = f" ({ts})" if ts else ""
            parts.append(f"### {who}{ts_badge}\n\n{text}\n")

    return "\n".join(parts).strip() + "\n"

def build_period_markdown(period, key, sessions):
    field_map = {"daily": "day", "weekly": "week", "monthly": "month"}
    field = field_map.get(period)
    if not field or not key:
        return None

    matched = [s for s in sessions if s.get("is_active") and s.get(field) == key]
    matched.sort(key=lambda s: s.get("date", ""))

    header = [
        f"---",
        f"period: {period}",
        f"key: \"{key}\"",
        f"sessions: {len(matched)}",
        f"exported_at: \"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\"",
        f"---\n",
        f"# Antigravity Clean Chat Digest — {key}\n",
        f"> **{len(matched)}** active sessions exported (tool calls, terminal output & thinking logs stripped).\n",
    ]

    if not matched:
        header.append("_No active sessions with transcripts found for this period._\n")
        return "\n".join(header)

    toc = ["## Index\n"]
    bodies = []
    for idx, s in enumerate(matched, 1):
        toc.append(f"{idx}. **{s['date']}** — `{s['project']}` — {s['title']}")
        md = build_session_markdown(s, include_frontmatter=False)
        if md:
            bodies.append(md.replace("# ", "## ", 1))

    return "\n".join(header) + "\n" + "\n".join(toc) + "\n\n---\n\n" + "\n\n---\n\n".join(bodies) + "\n"

def build_project_markdown(project_name, sessions):
    if not project_name:
        return None
    matched = [s for s in sessions if s.get("is_active") and s.get("project") == project_name]
    matched.sort(key=lambda s: s.get("date", ""))

    header = [
        f"---",
        f"project: \"{project_name}\"",
        f"sessions: {len(matched)}",
        f"exported_at: \"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\"",
        f"---\n",
        f"# Antigravity Project Digest — {project_name}\n",
        f"> **{len(matched)}** active sessions exported (tool calls, terminal output & thinking logs stripped).\n",
    ]

    if not matched:
        header.append("_No active sessions with transcripts found for this project._\n")
        return "\n".join(header)

    toc = ["## Index\n"]
    bodies = []
    for idx, s in enumerate(matched, 1):
        toc.append(f"{idx}. **{s['date']}** — {s['title']}")
        md = build_session_markdown(s, include_frontmatter=False)
        if md:
            bodies.append(md.replace("# ", "## ", 1))

    return "\n".join(header) + "\n" + "\n".join(toc) + "\n\n---\n\n" + "\n\n---\n\n".join(bodies) + "\n"

class LiveHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/export-md"):
            try:
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                sessions, _ = collect_data(limit=500)

                if "id" in qs and qs["id"]:
                    cid = qs["id"][0]
                    meta = next((s for s in sessions if s["id"] == cid), {
                        "id": cid, "title": cid, "date": "", "project": "", "model": ""
                    })
                    md = build_session_markdown(meta, include_frontmatter=True)
                    if md is None:
                        self.send_response(404)
                        self.end_headers()
                        self.wfile.write(b"Transcript not found")
                        return
                    day_prefix = (meta.get("day") or datetime.datetime.now().strftime("%Y-%m-%d"))
                    fname = f"{day_prefix}_{_safe_slug(meta.get('title'), cid[:8])}.md"
                elif "period" in qs and "key" in qs:
                    period = qs["period"][0]
                    key = qs["key"][0]
                    md = build_period_markdown(period, key, sessions)
                    if md is None:
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(b"Invalid period/key")
                        return
                    fname = f"antigravity_{_safe_slug(key, period)}.md"
                elif "project" in qs and qs["project"]:
                    project_name = qs["project"][0]
                    md = build_project_markdown(project_name, sessions)
                    if md is None:
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(b"Invalid project")
                        return
                    fname = f"antigravity_project_{_safe_slug(project_name, 'project')}.md"
                else:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"Missing id, project, or period+key parameter")
                    return

                payload = md.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except Exception as e:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(str(e).encode("utf-8"))
        elif self.path.startswith("/api/stats"):
            try:
                qs = parse_qs(urlparse(self.path).query)
                since_dt = None
                if "since" in qs and qs["since"]:
                    try:
                        since_dt = datetime.datetime.fromtimestamp(int(qs["since"][0]) / 1000.0)
                    except Exception:
                        since_dt = None
                sessions, totals = collect_data(limit=250, since_dt=since_dt)
                data = json.dumps({"sessions": sessions, "totals": totals})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data.encode("utf-8"))
            except Exception as e:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(str(e).encode("utf-8"))
        elif self.path.startswith("/api/events"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            def send_ev(payload):
                msg = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                self.wfile.write(msg)
                self.wfile.flush()

            try:
                send_ev({"type": "hello", "demo": DEMO})
                offsets = {}
                watched = _get_recent_transcripts(limit=5)
                for idx, (sid, path) in enumerate(watched):
                    try:
                        with open(path, "r", encoding="utf-8", errors="ignore") as f:
                            lines = f.readlines()
                            offsets[path] = f.tell()
                            if idx == 0 and lines:
                                for line in lines[-4:]:
                                    for ev in _parse_transcript_line_to_events(sid, line.strip()):
                                        send_ev(ev)
                    except OSError:
                        pass

                last_scan = time.time()
                last_ping = time.time()
                demo_tick = 0
                while True:
                    now = time.time()
                    if DEMO and now - last_ping > 1.2:
                        demo_tools = ["read_file", "run_command", "edit_file", "search_web", "invoke_subagent"]
                        tname = demo_tools[demo_tick % len(demo_tools)]
                        send_ev({"type": "model_turn", "session": "demo-01", "model": "gemini-4-hydrogen", "input_tokens": 1800, "cache_tokens": 14000, "output_tokens": 260, "has_tools": True})
                        send_ev({"type": "tool_call", "session": "demo-01", "tool": tname})
                        demo_tick += 1
                        last_ping = now
                    else:
                        if now - last_scan > 3.0:
                            watched = _get_recent_transcripts(limit=5)
                            for sid, path in watched:
                                if path not in offsets:
                                    try:
                                        offsets[path] = os.path.getsize(path)
                                    except OSError:
                                        offsets[path] = 0
                            last_scan = now

                        for sid, path in watched:
                            try:
                                size = os.path.getsize(path)
                                prev = offsets.get(path, size)
                                if size < prev:
                                    prev = 0
                                if size > prev:
                                    with open(path, "r", encoding="utf-8", errors="ignore") as f:
                                        f.seek(prev)
                                        chunk = f.read()
                                        offsets[path] = f.tell()
                                    for line in chunk.splitlines():
                                        if line.strip():
                                            for ev in _parse_transcript_line_to_events(sid, line.strip()):
                                                send_ev(ev)
                            except OSError:
                                pass

                        if now - last_ping > 10.0:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            last_ping = now

                    time.sleep(0.25)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
        elif self.path.startswith("/flow"):
            flow_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flow.html")
            if os.path.isfile(flow_path):
                with open(flow_path, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(content)
            else:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"flow.html non trovato")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(INDEX_HTML.encode("utf-8"))

    def log_message(self, format, *args):
        # Mute console request logging to keep terminal clean
        return

def main():
    socketserver.TCPServer.allow_reuse_address = True
    try:
        server = http.server.ThreadingHTTPServer(("", PORT), LiveHandler)
    except Exception:
        server = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), LiveHandler)
    with server as httpd:
        url = f"http://localhost:{PORT}"
        if sys.stdout is not None:
            print(f"🚀 Antigravity Live Server attivo su: {url}")
            print("⚡ Polling automatico attivo ogni 3 secondi.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            if sys.stdout is not None:
                print("\nServer arrestato.")

if __name__ == "__main__":
    main()
