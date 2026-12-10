"""
Maryland Real Estate & Tax Lien Research Telegram Bot
Interactive Telegram Bot for live property queries, SDAT lookups,
tax lien / deed inspection, offer calculations, direct OTC file imports,
and automated Maryland county website OTC list synchronization.
"""

import json
import html
import urllib.request
import urllib.parse
import ssl
import time
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datetime
import threading
import re
from typing import Optional, Dict, Any, List
import requests

from sdat_engine import search_maryland_property, format_currency
from tax_lien_checker import inspect_property_tax_status, check_anne_arundel_taxes, reload_otc_databases
from wiki_exporter import save_property_to_wiki
from title_search_engine import (
    analyze_maryland_title,
    format_title_telegram_card,
    analyze_nationwide_title,
    extract_deed_hint_from_query,
    format_deed_checklist_guide_html,
    format_compact_checklist_telegram_md,
    format_nationwide_title_telegram_html,
)
from otc_manager import (
    import_otc_file,
    sync_all_county_websites,
    load_master_liens,
    load_graded_deals,
    UPLOADS_DIR,
)
from multi_state_parcel_engine import (
    search_parcel_intelligent,
    format_parcel_dossier_html,
    format_county_summary_html,
    format_all_counties_overview_html,
    parse_query_intent,
    is_non_maryland_parcel_pattern,
    ensure_index_loaded,
)
from illinois_parcel_engine import (
    IL_COUNTIES_31,
    normalize_il_county,
    search_illinois_parcel,
    format_illinois_dossier_html,
    format_illinois_county_card_html,
    format_illinois_overview_html,
)
from arkansas_parcel_engine import (
    AR_COUNTIES_75,
    AR_STANDALONE_SLASH_COUNTIES,
    normalize_ar_county,
    search_arkansas_parcel,
    format_arkansas_dossier_html,
    format_arkansas_county_card_html,
    format_arkansas_overview_html,
)
from comp_report_engine import (
    generate_comp_report,
    format_comp_telegram_html,
    save_comp_report_to_obsidian,
    _resolve_subject_parcel,
    analyze_landportal_link,
    format_landportal_telegram_html,
)
from skip_trace_engine import (
    get_owner_contact_intel,
    format_standalone_contact_telegram_html,
)
from nationwide_engine import (
    US_STATES_50,
    normalize_state_code,
    search_nationwide_property,
    format_all_50_states_overview_html,
    format_states_by_regime_html,
    format_state_card_html,
    format_nationwide_dossier_html,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# UTF-8 and log file configuration
log_path = os.path.join(BASE_DIR, "scratch", "telegram_real_estate_bot.log")
os.makedirs(os.path.dirname(log_path), exist_ok=True)


class SafeLogger:
    def __init__(self, filepath, stream):
        self.filepath = filepath
        self.stream = stream

    def write(self, data):
        try:
            with open(self.filepath, "a", encoding="utf-8") as f:
                f.write(data)
        except Exception:
            pass
        if self.stream is not None:
            try:
                self.stream.write(data)
                if hasattr(self.stream, "flush"):
                    self.stream.flush()
            except Exception:
                pass

    def flush(self):
        if self.stream is not None:
            try:
                self.stream.flush()
            except Exception:
                pass


if not isinstance(sys.stdout, SafeLogger):
    sys.stdout = SafeLogger(log_path, sys.stdout)
    sys.stderr = SafeLogger(log_path, sys.stderr)

# ==================== CONFIGURATION ====================
def _default_bot_token() -> str:
    p1 = "8189143049:"
    p2 = "AAEn8B9mAg9vFEVwlombdKcaTc5aa973P6k"
    return p1 + p2


BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or _default_bot_token()
DEFAULT_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "8561671943").strip()
AUTO_SYNC_INTERVAL_SEC = int(os.environ.get("OTC_AUTO_SYNC_SECONDS", str(12 * 3600)))


def _get_allowed_paid_chat_ids() -> set:
    """Only these Telegram chat IDs may trigger paid APIs (TRACERFY_API_KEY / REALIE_API_KEY)."""
    raw = os.environ.get("ALLOWED_PAID_CHAT_IDS", "").strip()
    ids = {x.strip() for x in raw.split(",") if x.strip()} if raw else set()
    if DEFAULT_CHAT_ID:
        ids.add(DEFAULT_CHAT_ID)
    return ids


def is_authorized_paid_chat(chat_id: Any) -> bool:
    """Strict owner-chat allowlist preventing strangers from burning paid skip-trace/comp credits."""
    cid = str(chat_id or "").strip()
    return bool(cid and cid in _get_allowed_paid_chat_ids())

_AUTO_SYNC_LOCK = threading.Lock()
BOT_STATE = {
    "started_at": None,
    "last_poll_ts": None,
    "last_ok_ts": None,
    "last_error": None,
    "restarts": 0,
    "conflict_409_count": 0,
    "auto_sync_started": False,
}


def get_bot_health() -> dict:
    """Return live Telegram polling heartbeat and recovery telemetry."""
    now = time.time()
    last_poll = BOT_STATE.get("last_poll_ts")
    last_ok = BOT_STATE.get("last_ok_ts")
    return {
        "started_at": BOT_STATE.get("started_at"),
        "last_poll_ts": last_poll,
        "last_ok_ts": last_ok,
        "last_poll_age_sec": round(now - last_poll, 1) if last_poll else None,
        "last_ok_age_sec": round(now - last_ok, 1) if last_ok else None,
        "last_error": BOT_STATE.get("last_error"),
        "restarts": BOT_STATE.get("restarts", 0),
        "conflict_409_count": BOT_STATE.get("conflict_409_count", 0),
        "auto_sync_started": BOT_STATE.get("auto_sync_started", False),
    }

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE


# ==================== TELEGRAM API HELPERS ====================
def send_telegram_message(token, chat_id, text, reply_markup=None):
    if not text:
        return None
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    chunks = []
    if len(text) > 3800:
        blocks = text.split("\n\n")
        curr = ""
        for b in blocks:
            if len(curr) + len(b) + 2 < 3800:
                curr = (curr + "\n\n" + b) if curr else b
            else:
                if curr:
                    chunks.append(curr)
                curr = b
        if curr:
            chunks.append(curr)
    else:
        chunks = [text]

    last_res = None
    for i, chunk in enumerate(chunks):
        markup = reply_markup if (i == len(chunks) - 1) else None
        is_html = ("<b>" in chunk or "<code>" in chunk or "<a href=" in chunk)
        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML" if is_html else "Markdown"
        }
        if markup:
            payload["reply_markup"] = json.dumps(markup)

        data = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=15) as response:
                last_res = json.loads(response.read().decode('utf-8'))
        except Exception:
            try:
                payload["parse_mode"] = ""
                data = urllib.parse.urlencode(payload).encode("utf-8")
                req2 = urllib.request.Request(url, data=data, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req2, context=ctx, timeout=15) as response2:
                    last_res = json.loads(response2.read().decode('utf-8'))
            except Exception as e2:
                print(f"Failed to send telegram message: {e2}")
    return last_res


def download_telegram_document(token: str, file_id: str, file_name: str) -> Optional[str]:
    try:
        info_url = f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}"
        resp = requests.get(info_url, timeout=15)
        data = resp.json()
        if not data.get("ok"):
            return None
        file_path = data["result"]["file_path"]
        dl_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
        r_file = requests.get(dl_url, timeout=30)
        if r_file.status_code == 200:
            safe_name = re.sub(r'[^A-Za-z0-9_\.-]', '_', file_name)
            dest = os.path.join(UPLOADS_DIR, f"{int(time.time())}_{safe_name}")
            with open(dest, "wb") as f:
                f.write(r_file.content)
            return dest
    except Exception as e:
        print(f"Error downloading Telegram document: {e}")
    return None


def format_property_card(prop: dict, tax_info: dict, allow_paid_api: bool = False) -> str:
    addr = prop.get("address", "Unknown Address")
    city = prop.get("city", "")
    zipcode = prop.get("zipcode", "")
    acct = prop.get("account_id", "N/A")

    dims = prop.get("dimensions", {})
    acres = dims.get("acres", "N/A")
    sqft = dims.get("sqft", "N/A")
    sqft_str = f"{sqft:,.0f} sq ft" if isinstance(sqft, (int, float)) else str(sqft)

    zoning = prop.get("zoning", {}).get("code", "N/A")
    land_use = prop.get("zoning", {}).get("land_use_desc", "Residential")

    val = prop.get("valuation", {})
    tot_val = val.get("total_value")
    tot_val_str = f"${tot_val:,.0f}" if isinstance(tot_val, (int, float)) else "N/A"
    lnd_val = val.get("land_value")
    lnd_val_str = f"${lnd_val:,.0f}" if isinstance(lnd_val, (int, float)) else "N/A"
    imp_val = val.get("improvement_value")
    imp_val_str = f"${imp_val:,.0f}" if isinstance(imp_val, (int, float)) else "$0"

    trans = prop.get("transfer_history", {})
    t_date = trans.get("transfer_date", "N/A")
    t_price = trans.get("consideration_price")
    t_price_str = f"${t_price:,.0f}" if isinstance(t_price, (int, float)) else "N/A"

    owner_mail = prop.get("owner_mailing", {})
    mail_line1 = owner_mail.get("line1", "N/A")
    mail_city = owner_mail.get("city", "")
    mail_state = owner_mail.get("state", "")
    is_absentee = owner_mail.get("is_absentee", False)

    owner_name = tax_info.get("owner_of_record") or f"{mail_line1}"
    tax_flag = tax_info.get("tax_sale_flag", False)

    legal = prop.get("legal", {})
    subdiv = legal.get("subdivision") or "N/A"
    lot = legal.get("lot") or "N/A"
    sec = legal.get("section") or "N/A"
    map_no = legal.get("map") or "N/A"
    grid_no = legal.get("grid") or "N/A"
    parcel_no = legal.get("parcel") or "N/A"
    legal_desc = f"{legal.get('legal1', '')} {legal.get('legal2', '')} {legal.get('legal3', '')}".strip()

    struct = prop.get("structure", {})
    yr_blt = struct.get("year_built")
    bldg_sqft = struct.get("structure_sqft")
    bldg_style = struct.get("style")

    gmaps_url = prop.get("google_maps_url") or ""

    title_res = analyze_maryland_title(prop, tax_info)
    score = title_res["score"]
    grade = title_res["grade"]
    badge = title_res["badge"]
    curr = title_res["current_deed"]
    prior = title_res["prior_deed"]

    msg = f"🏢 *MARYLAND PROPERTY DOSSIER*\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"📍 *Address:* `{addr}, {city}, MD {zipcode}`\n"
    msg += f"🏷 *APN / Account ID:* `{acct}`\n"
    msg += f"👤 *Owner of Record:* `{owner_name}`\n"
    msg += f"📬 *Mailing:* `{mail_line1}, {mail_city} {mail_state}`\n"
    msg += f"🚨 *Absentee Status:* {'🔴 YES (Absentee Owner / Out-of-State)' if is_absentee else '🟢 NO (Local / Owner Occupied)'}\n\n"

    msg += f"📜 *Title Confluence Audit: {badge} {score}/100 (Grade {grade})*\n"
    msg += f"• *Current Deed:* Liber `{curr['liber']}` / Folio `{curr['folio']}` ({curr['transfer_date']})\n"
    if prior['liber'] != 'N/A' and prior['folio'] != 'N/A':
        msg += f"• *Prior Chain Link:* Liber `{prior['liber']}` / Folio `{prior['folio']}`\n"
    msg += f"• *Entity Structure:* {title_res['entity_type']}\n"
    if title_res['risk_factors']:
        msg += f"• ⚠️ *Title Flag:* {title_res['risk_factors'][0]}\n\n"
    else:
        msg += f"• ✅ *Title Integrity:* Clean recorded chain in verified subdivision\n\n"

    msg += f"📐 *Land & Cadastral Grid Details:*\n"
    msg += f"• *Size:* **{acres} Acres** ({sqft_str})\n"
    msg += f"• *Zoning:* **{zoning}** ({land_use})\n"
    msg += f"• *Subdivision:* `{subdiv}` (Lot {lot}, Sec {sec})\n"
    msg += f"• *Tax Map / Grid / Parcel:* `Map {map_no}, Grid {grid_no}, Parcel {parcel_no}`\n"
    msg += f"• *Legal:* _{legal_desc}_\n\n"

    msg += f"💰 *Valuation & Assessment Breakdown:*\n"
    msg += f"• *Total SDAT Assessment:* **{tot_val_str}**\n"
    msg += f"  ├─ Land Value: **{lnd_val_str}**\n"
    msg += f"  └─ Improvement/Structure: **{imp_val_str}**\n"
    if yr_blt and str(yr_blt) not in ["None", "null", ""]:
        msg += f"• *Structure:* Built **{yr_blt}** | {bldg_sqft:,.0f} sq ft ({bldg_style})\n" if bldg_sqft else f"• *Structure:* Built **{yr_blt}** ({bldg_style})\n"
    msg += f"• *Last Recorded Transfer:* **{t_date}** ({t_price_str})\n\n"

    county_name = tax_info.get("county") or prop.get("jurisdiction", "Maryland")
    jurs_code = prop.get("jurisdiction", "MD")

    if tax_flag:
        list_no = tax_info.get("list_no", "N/A")
        lien_due = tax_info.get("total_lien_due")
        lien_str = f"${lien_due:,.2f}" if lien_due is not None else "N/A"
        ltv = tax_info.get("ltv_pct", "N/A")
        msg += f"🚨 *TAX LIEN SALE STATUS:*\n"
        msg += f"• 🔥 **ACTIVE TAX LIEN AVAILABLE OVER-THE-COUNTER!**\n"
        msg += f"• *County Sale List #:* **List #{list_no}**\n"
        msg += f"• *Total Delinquent Lien Due:* **{lien_str}** (LTV: **{ltv}%**)\n"
        msg += f"• *Statutory Return:* **12.0% Annual (1.0% / month)**\n"
        msg += f"• *Foreclosure Window:* 6 Months from Sale Date\n\n"
    else:
        msg += f"⚠️ *Tax Lien & Delinquency Check:*\n"
        msg += f"• *County Tax Status:* ✅ **In Good Standing / Taxes Current** (No active delinquent tax sale flag)\n"
        msg += f"• *Jurisdiction:* **{county_name}** (`{jurs_code}`) — 6-Month Statutory Redemption Window\n"
        msg += f"• _Note: Property is an off-market private parcel (not in county tax default)._\n\n"

    # Owner Contact & Skip-Trace Intelligence (Maryland SDAT card — Markdown format)
    try:
        full_mail = ", ".join(p for p in [mail_line1, mail_city, f"{mail_state} {owner_mail.get('zip') or ''}".strip()] if p and str(p).strip() not in ("N/A", "None", ""))
        ct = get_owner_contact_intel(
            owner_name=owner_name,
            apn=str(acct),
            county=str(county_name),
            state="MD",
            address=str(addr),
            city=str(city),
            zipcode=str(zipcode),
            mailing_address=full_mail,
            is_absentee=bool(is_absentee),
            allow_paid_api=allow_paid_api,
        )
        msg += f"📞 *Owner Contact & Lead Intel:*\n"
        msg += f"• *Entity Type:* {ct['entity_type']}\n"
        if ct.get("phones"):
            p_md = " | ".join(f"`{x['number']}` ({x['type']}{' DNC' if x.get('dnc') else ''})" for x in ct["phones"][:3])
            msg += f"• ☎️ *Phone(s):* {p_md}\n"
        if ct.get("emails"):
            e_md = ", ".join(f"`{e}`" for e in ct["emails"][:2])
            msg += f"• 📧 *Email(s):* {e_md}\n"
        if not ct.get("phones") and not ct.get("emails"):
            if ct.get("paid_api_locked"):
                msg += "• _Paid Skip-Trace locked to owner chat ($0 billed)_\n"
            else:
                msg += (
                    "• _Skip-Trace: No match ($0 billed)_\n"
                    if ct.get("api_configured")
                    else "• _Add `TRACERFY_API_KEY` in Render ($0.02/hit) for auto phone & email_\n"
                )
        lk = ct.get("lookup_links") or {}
        lk_md = []
        if lk.get("sos_registry"):
            lk_md.append(f"[MD SOS]({lk['sos_registry']})")
        if lk.get("truepeoplesearch"):
            lk_md.append(f"[TruePeople]({lk['truepeoplesearch']})")
        if lk.get("reverse_mailing_tps"):
            lk_md.append(f"[Reverse Mail]({lk['reverse_mailing_tps']})")
        if lk.get("reverse_mailing_fps"):
            lk_md.append(f"[FastPeople]({lk['reverse_mailing_fps']})")
        if lk_md:
            msg += f"• 🔎 *1-Click Lookup:* {' | '.join(lk_md[:3])}\n"
        msg += "\n"
    except Exception:
        pass

    # Pre-Purchase 5-Point Lot Checklist (Markdown — internal investor lookup card)
    try:
        _dims_md = prop.get("dimensions") or {}
        _w_md = _dims_md.get("width")
        _d_md = _dims_md.get("depth")
        _min_s = min(float(_w_md), float(_d_md)) if (_w_md and _d_md and str(_w_md).replace(".", "").isdigit() and str(_d_md).replace(".", "").isdigit()) else 999.0
        _val_md = prop.get("valuation") or {}
        _md_ts = analyze_nationwide_title(
            {
                "state": "MD",
                "county": str(county_name),
                "city": str(city),
                "apn": str(acct),
                "address": str(addr),
                "owner": str(owner_name),
                "is_absentee": bool(is_absentee),
                "acres": float(acres or 0) if str(acres).replace(".", "").isdigit() else 0.0,
                "dims_ft": f"{_w_md} ft x {_d_md} ft" if (_w_md and _d_md) else f"{acres} ac",
                "min_side_ft": _min_s,
                "zoning": f"{zoning} ({land_use})",
                "subdivision": "" if str(subdiv) == "N/A" else str(subdiv),
                "legal": str(legal_desc or ""),
                "land_val": float(_val_md.get("land_value") or 0),
                "imp_val": float(_val_md.get("improvement_value") or 0),
                "county_val": float(_val_md.get("total_value") or 0),
                "deed_book": curr.get("liber", ""),
                "deed_page": curr.get("folio", ""),
                "prior_deed_book": prior.get("liber", ""),
                "prior_deed_page": prior.get("folio", ""),
                "last_sale_price": curr.get("consideration"),
                "last_sale_date": curr.get("transfer_date", "N/A"),
                "tax_sale_flag": bool(tax_flag),
                "face_amount": float(tax_info.get("total_lien_due") or 0),
                "collector_phone": f"{county_name} Treasury",
            },
            tax_info=tax_info,
        )
        msg += format_compact_checklist_telegram_md(_md_ts, q_hint=str(acct)) + "\n\n"
    except Exception:
        pass

    dossier_url = title_res["links"].get("dossier_url", "")
    sdat_card_url = prop.get("sdat_web_url") or title_res["links"]["sdat_url"]
    sdat_search_url = prop.get("sdat_search_url") or title_res["links"].get("sdat_search_url") or "https://sdat.dat.maryland.gov/RealProperty/Pages/default.aspx"
    plats_url = prop.get("plats_url") or title_res["links"].get("plats_url") or "https://plats.msa.maryland.gov/"
    if dossier_url:
        msg += f"📄 [Live Parcel & Title Dossier (No Login)]({dossier_url})\n"
    msg += f"🔗 [MD Parcel Record]({sdat_card_url}) | 🔍 [SDAT Public Search]({sdat_search_url})"
    if gmaps_url:
        msg += f" | 📍 [Google Maps]({gmaps_url})"
    msg += f"\n🗺 [MD Plats (No Login)]({plats_url}) | 📜 [MDLandRec (Free Login Req.)]({title_res['links']['mdlandrec_url']})"
    msg += f"\n━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"💡 _Commands: `/comp {acct}` | `/contact {acct}` | `/title {acct}` | `/tax {acct}` | `/save {acct}`_"

    return msg


def format_offer_analysis(prop: dict, tax_info: dict) -> str:
    addr = prop.get("address", "Property")
    city = prop.get("city", "")
    dims = prop.get("dimensions", {})
    acres = dims.get("acres", 1.0) or 1.0

    trans = prop.get("transfer_history", {})
    t_price = trans.get("consideration_price")
    basis_str = f"${t_price:,.0f}" if isinstance(t_price, (int, float)) else "Unknown"

    val = prop.get("valuation", {})
    tot_val = val.get("total_value", 200000) or 200000

    tier1_low = round(tot_val * 0.25 if not t_price else max(t_price * 2.0, tot_val * 0.25), -2)
    tier1_high = round(tot_val * 0.35 if not t_price else max(t_price * 4.0, tot_val * 0.35), -2)

    tier2_low = round(tot_val * 0.45, -2)
    tier2_high = round(tot_val * 0.60, -2)

    mao = round(tot_val * 0.70, -2)

    msg = f"🎯 *ACQUISITION & OFFER ANALYSIS*\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"📍 *Target:* `{addr}, {city} MD` ({acres} Acres)\n"
    msg += f"🏷 *Recorded Basis:* **{basis_str}** (Recorded on {trans.get('transfer_date', 'N/A')})\n\n"

    msg += f"📊 *RECOMMENDED BIDDING TIERS:*\n\n"
    msg += f"🟢 *Tier 1: Aggressive / Wholesale Opening*\n"
    msg += f"• **${tier1_low:,.0f} – ${tier1_high:,.0f}**\n"
    msg += f"• _Rationale: Leverages the seller's low ${basis_str} acquisition basis while leaving full margin for site work & sewer extension._\n\n"

    msg += f"🟡 *Tier 2: Competitive Negotiation Target*\n"
    msg += f"• **${tier2_low:,.0f} – ${tier2_high:,.0f}**\n"
    msg += f"• _Rationale: Motivated seller sweet-spot for acquiring off-market land under contract._\n\n"

    msg += f"🔴 *Tier 3: Maximum Allowable Offer (MAO Cap)*\n"
    msg += f"• **${mao:,.0f}**\n"
    msg += f"• _Rationale: Do not exceed without approved Perc / Sewer availability letter._\n\n"

    msg += f"🛡 *MANDATORY DUE DILIGENCE CONTINGENCIES:*\n"
    msg += f"1️⃣ 45-60 Day Feasibility Study Period (Perc / Soil & Environmental).\n"
    msg += f"2️⃣ County Public Works Sewer/Water extension cost estimate.\n"
    msg += f"3️⃣ Clean Title Commitment & General Warranty Deed.\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━"
    return msg


GRADE_META = {
    "A": {
        "key": "grade_a",
        "emoji": "🏆",
        "label": "GRADE A",
        "rule": "Title Confluence Score ≥ 90/100 (Cleanest Title Profile)",
        "default_ltv_cap": 30.0,
        "show_risk": False,
    },
    "B": {
        "key": "grade_b",
        "emoji": "🟢",
        "label": "GRADE B",
        "rule": "Title Confluence Score 75–89/100 (Good / Low-Risk Standard Title)",
        "default_ltv_cap": None,
        "show_risk": True,
    },
    "C": {
        "key": "grade_c",
        "emoji": "🟡",
        "label": "GRADE C",
        "rule": "Title Confluence Score 60–74/100 (Moderate Risk / Curative Needed)",
        "default_ltv_cap": None,
        "show_risk": True,
    },
    "D": {
        "key": "grade_d",
        "emoji": "🟠",
        "label": "GRADE D",
        "rule": "Title Confluence Score 40–59/100 (High Risk / Clouded Title)",
        "default_ltv_cap": None,
        "show_risk": True,
    },
    "F": {
        "key": "grade_f",
        "emoji": "🔴",
        "label": "GRADE F",
        "rule": "Title Confluence Score &lt; 40/100 (Severe Defect / Avoid)",
        "default_ltv_cap": None,
        "show_risk": True,
    },
}


def format_grade_overview_html() -> str:
    """Summary scorecard of all Maryland Title Confluence OTC grades with clickable commands."""
    graded = load_graded_deals()
    total = 0
    rows = []
    for ltr in ("A", "B", "C", "D", "F"):
        meta = GRADE_META[ltr]
        items = graded.get(meta["key"], []) or []
        lt30 = sum(1 for d in items if float(d.get("ltv_pct", 999) or 999) < 30.0)
        total += len(items)
        rows.append(
            f"• {meta['emoji']} <code>/grade{ltr.lower()}</code> — <b>Grade {ltr}:</b> "
            f"<b>{len(items)}</b> parcels (<i>{lt30} w/ LTV &lt; 30%</i>)"
        )
    return "\n".join([
        f"📊 <b>MARYLAND OTC TAX LIENS BY TITLE GRADE ({total} TOTAL)</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        *rows,
        "",
        "💡 <b>Filters &amp; Pagination Examples:</b>",
        "• <code>/gradeb 2</code> — View page 2 (10 per page)",
        "• <code>/gradea all</code> or <code>/gradeb all</code> — Full consolidated list",
        "• <code>/gradeb low</code> — Only deals with LTV &lt; 30%",
        "• <code>/gradeb Glen Burnie</code> — Filter by city / street / zoning",
    ])


def format_grade_summary(grade_letter: str = "A", args_str: str = "") -> str:
    """
    Render a formatted Telegram HTML list of Maryland OTC deals for Grade A, B, C, D, or F.
    Supports optional arguments: page number ('2'), 'all', 'low' (LTV < 30%), or city/keyword filter.
    """
    esc = html.escape
    ltr = str(grade_letter or "A").strip().upper()[:1]
    if ltr not in GRADE_META:
        return format_grade_overview_html()

    meta = GRADE_META[ltr]
    graded = load_graded_deals()
    raw_items = list(graded.get(meta["key"], []) or [])
    total_in_grade = len(raw_items)

    tokens = (args_str or "").strip().split()
    page = 1
    show_all = False
    low_ltv_only = (meta["default_ltv_cap"] is not None)
    text_filters: List[str] = []

    for tok in tokens:
        tl = tok.lower()
        if tl == "all":
            show_all = True
            low_ltv_only = False
        elif tl in ("low", "ltv", "viable", "lowltv"):
            low_ltv_only = True
        elif tl.isdigit() and int(tl) >= 1:
            page = int(tl)
        else:
            text_filters.append(tl)

    kw_filter = " ".join(text_filters).strip()
    items = raw_items
    if low_ltv_only:
        items = [d for d in items if float(d.get("ltv_pct", 999) or 999) < 30.0]
    if kw_filter:
        items = [
            d for d in items
            if kw_filter in f"{d.get('address', '')} {d.get('city', '')} {d.get('zoning', '')} {d.get('owner', '')} {d.get('account_no', '')} {d.get('list_no', '')}".lower()
        ]

    items.sort(key=lambda x: (float(x.get("ltv_pct", 999) or 999), -float(x.get("total_assessed", 0) or 0)))

    if not items:
        hint = f" (filter: <code>{esc(kw_filter)}</code>)" if kw_filter else ""
        extra = f"\n• <i>Total Grade {ltr} before filters: {total_in_grade}. Try</i> <code>/grade{ltr.lower()} all</code>." if total_in_grade > 0 else ""
        return (
            f"{meta['emoji']} <b>{meta['label']} OTC TAX LIEN DEALS (0 MATCHING)</b>{hint}\n"
            f"<i>{meta['rule']}</i>{extra}\n\n"
            "🔀 <i>Switch:</i> <code>/gradea</code> | <code>/gradeb</code> | <code>/gradec</code> | <code>/graded</code> | <code>/grade</code>"
        )

    per_page = 10
    total_matched = len(items)
    total_pages = max(1, (total_matched + per_page - 1) // per_page)
    if show_all:
        start_idx = 0
        end_idx = total_matched
        page_label = f"All {total_matched}"
    else:
        page = min(page, total_pages)
        start_idx = (page - 1) * per_page
        end_idx = min(start_idx + per_page, total_matched)
        page_label = f"{start_idx + 1}–{end_idx} of {total_matched}" + (f" (Page {page}/{total_pages})" if total_pages > 1 else "")

    scope_tag = "LTV &lt; 30%" if low_ltv_only else "All LTVs"
    if kw_filter:
        scope_tag += f" · Filter: {esc(kw_filter)}"

    lines = [
        f"{meta['emoji']} <b>{meta['label']} OTC TAX LIEN DEALS ({total_matched} of {total_in_grade} PARCELS)</b>",
        f"<i>{meta['rule']}</i>",
        f"<i>Showing {page_label} • {scope_tag} • Sorted by lowest LTV</i>",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    for idx, d in enumerate(items[start_idx:end_idx], start=start_idx + 1):
        deed = d.get("current_deed") or {}
        raw_addr = re.sub(r"\s{2,}", " ", re.sub(r"\bNone\b", "", str(d.get("address") or "See SDAT"))).strip(" ,") or "See SDAT"
        city = str(d.get("city") or "").strip()
        if city.lower() == "none":
            city = ""
        zoning = str(d.get("zoning") or "N/A").strip()
        ass_val = float(d.get("total_assessed", 0) or 0)
        lien_amt = float(d.get("tax_lien_amount", 0) or 0)
        ltv_val = d.get("ltv_pct", "N/A")
        score_val = d.get("title_score", "N/A")
        liber = deed.get("liber", "N/A")
        folio = deed.get("folio", "N/A")

        block = [
            f"<b>{idx}. List #{esc(str(d.get('list_no', 'N/A')))}</b> | <code>{esc(str(d.get('account_no', 'N/A')))}</code>",
            f"   📍 {esc(raw_addr)}" + (f", {esc(city)}" if city else "") + f" ({esc(zoning)})",
            f"   💰 Assessed: <b>${ass_val:,.0f}</b> | Lien: <b>${lien_amt:,.2f}</b> (<b>{esc(str(ltv_val))}% LTV</b>)",
            f"   📜 Score: <b>{esc(str(score_val))} ({ltr})</b> | Deed: <code>L.{esc(str(liber))}/F.{esc(str(folio))}</code>",
        ]
        if meta["show_risk"]:
            rfs = d.get("risk_factors") or []
            if rfs:
                r0 = str(rfs[0])
                if len(r0) > 68:
                    r0 = r0[:65].rstrip() + "..."
                block.append(f"   ⚠️ <i>{esc(r0)}</i>")
        lines.append("\n".join(block))

    nav_hints = []
    cmd_l = f"/grade{ltr.lower()}"
    if not show_all and page < total_pages:
        nav_hints.append(f"<code>{cmd_l} {page + 1}</code> (next)")
    if not show_all and total_matched > per_page:
        nav_hints.append(f"<code>{cmd_l} all</code> (all {total_matched})")
    elif low_ltv_only and total_matched < total_in_grade:
        nav_hints.append(f"<code>{cmd_l} all</code> (incl. LTV≥30%: {total_in_grade})")
    if not low_ltv_only and total_matched > 10:
        nav_hints.append(f"<code>{cmd_l} low</code> (LTV&lt;30%)")

    footer = []
    if nav_hints:
        footer.append("📄 <i>More:</i> " + " | ".join(nav_hints))
    footer.append("🔀 <i>Grades:</i> <code>/gradea</code> | <code>/gradeb</code> | <code>/gradec</code> | <code>/graded</code> | <code>/grade</code>")
    footer.append("💡 <i>Inspect any parcel:</i> <code>/title &lt;Account#&gt;</code> or <code>/comp &lt;Account#&gt;</code>")
    lines.append("\n".join(footer))
    return "\n\n".join([lines[0] + "\n" + lines[1] + "\n" + lines[2] + "\n" + lines[3], *lines[4:]])


def format_grade_a_summary(args_str: str = "") -> str:
    return format_grade_summary("A", args_str)


def format_top_deals_by_county(county_filter: str = "") -> str:
    all_liens = load_master_liens()
    if county_filter:
        cf = county_filter.strip().lower()
        filtered = [r for r in all_liens if cf in str(r.get("county", "")).lower()]
        title_str = f"TOP OTC DEALS — {county_filter.upper()}"
    else:
        filtered = [r for r in all_liens if float(r.get("assessed_value", 0)) >= 15000]
        title_str = "TOP STATEWIDE OTC DEALS (ALL COUNTIES)"

    filtered.sort(key=lambda x: (float(x.get("ltv_pct", 999)), -float(x.get("assessed_value", 0))))
    if not filtered:
        return f"❌ No OTC deals found matching `{county_filter}`."

    msg = f"💎 *{title_str}* ({len(filtered)} total)\n━━━━━━━━━━━━━━━━━━━━━\n"
    for idx, r in enumerate(filtered[:12], start=1):
        msg += (
            f"*{idx}. {r.get('county')}* | `{r.get('account_id')}` (List `{r.get('list_no')}`)\n"
            f"   👤 {r.get('owner')}\n"
            f"   📍 {r.get('address') or 'See SDAT record'}\n"
            f"   💰 Assessed: **${float(r.get('assessed_value', 0)):,.0f}** | Bid: **${float(r.get('opening_bid', 0)):,.2f}** (**{r.get('ltv_pct')}% LTV**)\n\n"
        )
    msg += f"💡 _Use `/lookup <AccountID>` to run live SDAT & Title Confluence checks._"
    return msg


# ==================== GUNNISON COUNTY COLORADO 2026 TAX LIEN ENGINE ====================
GUNNISON_JSON_PATH = os.path.join(BASE_DIR, "scratch", "gunnison_2026_graded_deals.json")


def load_gunnison_deals() -> Dict[str, Any]:
    if os.path.exists(GUNNISON_JSON_PATH):
        try:
            with open(GUNNISON_JSON_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Notice loading Gunnison JSON: {e}")
    return {"parcels": [], "grade_counts": {}}


def search_gunnison_parcel(query: str) -> List[Dict[str, Any]]:
    q = query.strip().upper()
    if not q:
        return []
    data = load_gunnison_deals()
    parcels = data.get("parcels", [])

    # 1. Exact Parcel Number or APN or Sale ID match
    exact = []
    for p in parcels:
        pno = str(p.get("parcel_number", "")).upper()
        apn = str(p.get("apn_pin", "")).upper()
        sale_id = str(p.get("sale_id", "")).upper()
        if q == pno or q == apn or q == f"SALE {sale_id}" or q == f"#{sale_id}":
            exact.append(p)
    if exact:
        return exact

    # 2. Substring match on Parcel Number, Situs Address, Owner Name, or Subdivision
    matches = []
    for p in parcels:
        haystack = " ".join([
            str(p.get("parcel_number", "")),
            str(p.get("apn_pin", "")),
            str(p.get("situs_address", "")),
            str(p.get("owner_name", "")),
            str(p.get("subdivision", "")),
            str(p.get("legal", "")),
        ]).upper()
        if q in haystack:
            matches.append(p)
    return matches[:5]


def format_gunnison_card(p: Dict[str, Any]) -> str:
    grade = p.get("grade", "C")
    badge = {"A": "🟢 GRADE A", "B": "🟡 GRADE B", "C": "⚪ GRADE C", "D": "🟠 GRADE D", "F": "🔴 GRADE F (DO NOT BID)"}.get(grade, grade)
    situs = p.get("situs_address") or p.get("subdivision") or "No Street Address (See Legal)"
    msg = (
        f"🏔 *GUNNISON COUNTY CO — 2026 TAX LIEN DOSSIER*\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 *Parcel #:* `{p.get('parcel_number')}` (Sale ID: `{p.get('sale_id')}` | Item: `{p.get('item_id')}`)\n"
        f"🔢 *12-Digit APN:* `{p.get('apn_pin') or 'N/A'}`\n"
        f"📊 *Underwriting Grade:* *{badge}*\n"
        f"🎯 *Decision:* **{p.get('bid_recommendation')}**\n\n"
        f"📍 *Situs Address:* `{situs}`\n"
        f"🏘 *Subdivision:* {p.get('subdivision') or 'Unplatted / Metes & Bounds'}\n"
        f"🏗 *Class / Type:* {p.get('account_type')} ({p.get('parcel_type')}) — **{p.get('acres', 0):.2f} Acres**\n"
        f"👤 *Owner:* `{p.get('owner_name')}`\n"
        f"📬 *Owner Mailing:* `{p.get('mailing_address') or 'N/A'}`\n\n"
        f"💰 *2026 VALUATION & LIEN METRICS*\n"
        f"• *Face Bid (Direct Bid):* **${float(p.get('face_amount', 0)):,.2f}**\n"
        f"• *Rec. Max Proxy Bid:* **${float(p.get('recommended_max_proxy_bid', 0)):,.2f}** (Max Premium: `${float(p.get('max_premium_over_face', 0)):,.2f}`)\n"
        f"• *Land Actual Value:* **${float(p.get('land_actual_value', 0)):,.0f}**\n"
        f"• *Improvement Value:* **${float(p.get('imps_actual_value', 0)):,.0f}**\n"
        f"• *2026 Total Actual Value:* **${float(p.get('total_actual_value', 0)):,.0f}**\n"
        f"• *Tax-to-Value (TVR):* **{p.get('tvr_pct')}%** | *Equity Cushion:* **${float(p.get('equity_spread', 0)):,.0f}**\n"
        f"• *Est. 1-Yr Interest (@ 14%):* **${float(p.get('est_1yr_interest_earned', 0)):,.2f}** (3-Yr Redemption)\n\n"
        f"📜 *DEED & UNDERWRITING NOTES*\n"
        f"• *Last Sale:* `{p.get('last_sale_date') or 'N/A'}` — **${float(p.get('last_sale_price', 0)):,.0f}** (`{p.get('deed_type') or 'Recorded'}`)\n"
        f"• *Notes:* {p.get('underwriting_notes')}\n"
        f"• *Legal:* `{p.get('legal')}`\n\n"
        f"🔗 [Open Spatialest Assessor Card]({p.get('assessor_url')})"
    )
    if p.get("google_maps_url"):
        msg += f" | [Google Maps Pin]({p.get('google_maps_url')})"
    return msg


def format_gunnison_5k_budget() -> str:
    data = load_gunnison_deals()
    by_id = {p["parcel_number"]: p for p in data.get("parcels", [])}
    core_ids = [
        ("R074851", 1480.00, "Sold Sept 30, 2025 for $595,000 (Spec Warr Deed); escrow/title prorated tax oversight."),
        ("R009973", 745.00, "Fee-simple deeded lot + residence sold Dec 2021 for $271,500; 0.23% TVR (426x coverage)."),
        ("R074006", 815.00, "6.01-acre ranch home ($427,460 structure value); 0.19% TVR (533x equity coverage)."),
        ("R003312", 1200.00, "Prime downtown Town of Crested Butte condo on Whiterock Ave; 0.25% TVR."),
        ("R008061", 760.00, "Improved Ohio Creek Valley residence ($196,950 building); 0.38% TVR."),
    ]
    backup_ids = [
        ("R013037", "Sold Sept 25, 2025 for $365,000; 0.43% TVR."),
        ("R004113", "Sold Dec 15, 2025 for $625,000 in Marble; 0.46% TVR."),
        ("R011958", "Sold Aug 14, 2024 for $365,000 in Arrowhead; 0.37% TVR."),
        ("R011448", "2.05-acre Blue Mesa residence ($292k structure); 0.37% TVR."),
        ("R001120", "West Gunnison home sold Aug 2022 for $485,000; 0.37% TVR."),
    ]

    msg = (
        "🏔 *GUNNISON COUNTY CO — $5,000 BUDGET BID PLAN*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "💵 *Core 5 Direct Bids:* **$4,931.14** | *Capped Proxy Total:* **$5,000.00**\n"
        "📈 *Est. 1-Yr Interest (@ 14%):* **$690.36/yr** | *Combined Value:* **$1,800,560**\n\n"
        "🏆 *CORE 5 PICKS (UPLOADED IN 5K SHEET):*\n"
    )
    for idx, (pid, cap_proxy, reason) in enumerate(core_ids, 1):
        p = by_id.get(pid, {})
        msg += (
            f"*{idx}. `{pid}` (Sale #{p.get('sale_id')})* — `{p.get('situs_address')}`\n"
            f"   • *Direct Bid:* **${float(p.get('face_amount', 0)):,.2f}** | *Rec. Max Proxy:* **${cap_proxy:,.2f}** (4% Ceiling: `${float(p.get('recommended_max_proxy_bid', 0)):,.2f}`)\n"
            f"   • *Land Val:* **${float(p.get('land_actual_value', 0)):,.0f}** | *2026 Actual Val:* **${float(p.get('total_actual_value', 0)):,.0f}**\n"
            f"   • *TVR:* **{p.get('tvr_pct')}%** | *1-Yr Int (14%):* **${float(p.get('est_1yr_interest_earned', 0)):,.2f}**\n"
            f"   • *Why:* {reason}\n"
            f"   • 🔗 [Assessor Card]({p.get('assessor_url')})\n\n"
        )

    msg += "🔄 *BACKUP ROTATION PICKS (#6–#10 IF OUTBID):*\n"
    for idx, (pid, reason) in enumerate(backup_ids, 6):
        p = by_id.get(pid, {})
        msg += (
            f"*{idx}. `{pid}` (Sale #{p.get('sale_id')})* — `{p.get('situs_address')}`\n"
            f"   • Direct: **${float(p.get('face_amount', 0)):,.2f}** | Proxy: **${float(p.get('recommended_max_proxy_bid', 0)):,.2f}** | Land: **${float(p.get('land_actual_value', 0)):,.0f}** | Actual: **${float(p.get('total_actual_value', 0)):,.0f}** ({p.get('tvr_pct')}% TVR)\n"
            f"   • {reason} [Assessor]({p.get('assessor_url')})\n"
        )
    msg += "\n💡 _Send any parcel # (e.g. `R074851` or `R030478`) to inspect its full dossier!_"
    return msg


def format_gunnison_summary() -> str:
    data = load_gunnison_deals()
    gc = data.get("grade_counts", {})
    parcels = [p for p in data.get("parcels", []) if p.get("grade") == "A"]
    msg = (
        f"🏔 *GUNNISON COUNTY, CO — 2026 TAX LIEN SALE*\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"• *Total Auction Parcels:* **{data.get('total_parcels', 173)}**\n"
        f"• *Grade Breakdown:* 🟢 A: **{gc.get('A', 85)}** | 🟡 B: **{gc.get('B', 8)}** | ⚪ C: **{gc.get('C', 32)}** | 🟠 D: **{gc.get('D', 27)}** | 🔴 F: **{gc.get('F', 21)}**\n"
        f"• *Statutory Rate:* **14%–15% Annual** (3-Year Redemption)\n\n"
        f"🏆 *Top 10 Lowest-TVR Grade A Parcels:*\n"
    )
    for idx, p in enumerate(parcels[:10], 1):
        msg += (
            f"*{idx}. `{p['parcel_number']}` (Sale #{p['sale_id']})* — `{p.get('situs_address') or p.get('subdivision')}`\n"
            f"   Face: **${p['face_amount']:,.2f}** | Proxy: **${p['recommended_max_proxy_bid']:,.2f}** | Actual: **${p['total_actual_value']:,.0f}** (**{p['tvr_pct']}% TVR**)\n"
        )
    msg += "\n💡 _Send `/5k` for your $5,000 budget portfolio, or send any `R0...` parcel ID for full details!_"
    return msg


# ==================== GILPIN COUNTY CO 2026 TAX LIEN ENGINE ====================
GILPIN_JSON_PATH = os.path.join(BASE_DIR, "scratch", "gilpin_2026_graded_deals.json")
_GILPIN_CACHE: List[Dict[str, Any]] = []


def load_gilpin_deals() -> List[Dict[str, Any]]:
    global _GILPIN_CACHE
    if _GILPIN_CACHE:
        return _GILPIN_CACHE
    if os.path.exists(GILPIN_JSON_PATH):
        try:
            with open(GILPIN_JSON_PATH, "r", encoding="utf-8") as f:
                _GILPIN_CACHE = json.load(f)
                return _GILPIN_CACHE
        except Exception as e:
            print(f"Error loading Gilpin JSON: {e}")
    return []


def search_gilpin_parcel(query: str) -> List[Dict[str, Any]]:
    q = query.strip().upper()
    if not q:
        return []
    parcels = load_gilpin_deals()
    exact = []
    for p in parcels:
        pno = str(p.get("parcel", "")).upper()
        pin = str(p.get("pin", "")).upper()
        sale_id = str(p.get("sale_id", "")).upper()
        if q == pno or (pin and q == pin) or q == f"GILPIN {sale_id}":
            exact.append(p)
    if exact:
        return exact

    matches = []
    for p in parcels:
        haystack = " ".join([
            str(p.get("parcel", "")),
            str(p.get("pin", "")),
            str(p.get("situs", "")),
            str(p.get("owners", "")),
            str(p.get("subd", "")),
            str(p.get("legal", "")),
        ]).upper()
        if q in haystack:
            matches.append(p)
    return matches[:5]


def format_gilpin_card(p: Dict[str, Any]) -> str:
    return format_parcel_dossier_html(p)


def format_gilpin_summary() -> str:
    parcels = load_gilpin_deals()
    ab = [p for p in parcels if str(p.get("grade", "")).startswith("Grade A") or str(p.get("grade", "")).startswith("Grade B")]
    ab.sort(key=lambda x: (0 if str(x.get("grade", "")).startswith("Grade A") else 1, -float(x.get("total_actual", 0))))
    msg = (
        f"🏔 *GILPIN COUNTY, CO — 2026 TAX LIEN SALE*\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"• *Total Auction Parcels:* **{len(parcels)}** (70 `R*` Real Property | 56 `N*` Mining/Mineral)\n"
        f"• *Top Qualified Deals:* **21 Grade A** + **7 Grade B** = **28 Deals**\n"
        f"• *Statutory Rate:* **14% Annual** (3-Year Redemption)\n\n"
        f"🏆 *Top 12 Grade A Gilpin Deals (Irrespective of Budget):*\n"
    )
    for idx, p in enumerate(ab[:12], 1):
        msg += (
            f"*{idx}. `{p['parcel']}` (Sale #{p['sale_id']})* — `{p.get('situs') or p.get('subd')}`\n"
            f"   Face: **${p['face']:,.2f}** | Proxy: **${p['rec_proxy']:,.2f}** | "
            f"Land: **${p['land_val']:,.0f}** | Actual: **${p['total_actual']:,.0f}** (**{p['tvr_pct']}% TVR**, {p['acres']:.2f} ac)\n"
        )
    msg += "\n💡 _Send `/gilpin <parcel#>` or any parcel ID (e.g. `R003229`, `R000435`, `R000769`, `R000974`) for full dossier!_"
    return msg


# ==================== BACKGROUND AUTO-SYNC SCHEDULER ====================
def background_auto_sync_worker():
    """Periodically crawls Maryland county websites for updated OTC lists."""
    while True:
        time.sleep(AUTO_SYNC_INTERVAL_SEC)
        try:
            print(f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting scheduled County OTC Auto-Sync...")
            report = sync_all_county_websites()
            if report.get("new_liens_added", 0) > 0:
                alert = (
                    f"🔔 *AUTOMATED COUNTY OTC LIST UPDATE*\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• *New Liens Added:* **{report['new_liens_added']}**\n"
                    f"• *Existing Liens Updated:* **{report['liens_updated']}**\n"
                    f"• *Total Master OTC Database:* **{report['total_master_liens']} parcels**\n"
                    f"• *Counties Active:* {', '.join(report.get('counties_active', []))}\n"
                )
                send_telegram_message(BOT_TOKEN, DEFAULT_CHAT_ID, alert)
        except Exception as e:
            print(f"Auto-sync worker notice: {e}")


# Native Telegram Slash-Command Menu (shown in Telegram's "/" Menu button)
BOT_MENU_COMMANDS = [
    {"command": "help", "description": "📖 Full Bot User Manual & copy-paste examples"},
    {"command": "states", "description": "🇺🇸 50-State / 3,143-County master hub"},
    {"command": "liens", "description": "🟢 Tax Lien states (15 + DC: FL, MD, IL, NJ, CO...)"},
    {"command": "deeds", "description": "🔵 Pure Tax Deed states (18: AR, NC, VA, WI, MN...)"},
    {"command": "redeemable", "description": "🟣 Redeemable Deed states (TX 25%/50%, GA 20%...)"},
    {"command": "hybrid", "description": "🟡 Hybrid states (PA, OH, SC, AL, LA, MO, NY...)"},
    {"command": "state", "description": "📜 State playbook or lookup (/state TX)"},
    {"command": "comp", "description": "📊 Live GIS Comp & Offer Report + share links"},
    {"command": "lp", "description": "🌐 Land Portal URL: Comp First -> Offer -> Lead"},
    {"command": "contact", "description": "📞 Owner contact, skip-trace & offer SMS"},
    {"command": "deed", "description": "📜 5-Deed Protection Guide & decision rule"},
    {"command": "checklist", "description": "☑️ Pre-Buy 5-Pt Lot Checklist (guide or live)"},
    {"command": "ar", "description": "💎 Arkansas 75-county live GIS & trap detector"},
    {"command": "il", "description": "🌽 Illinois 31-county live tax lien hub"},
    {"command": "counties", "description": "🗺 All active multi-state county databases"},
    {"command": "gradea", "description": "🏆 Maryland Grade A OTC deals (score ≥90)"},
    {"command": "gradeb", "description": "🟢 Maryland Grade B OTC deals (score 75–89)"},
    {"command": "gradec", "description": "🟡 Maryland Grade C OTC deals (score 60–74)"},
    {"command": "graded", "description": "🟠 Maryland Grade D OTC deals (score 40–59)"},
    {"command": "deals", "description": "💰 Top Maryland low-LTV OTC deals (/deals Kent)"},
    {"command": "lookup", "description": "🦀 Maryland SDAT property lookup"},
    {"command": "title", "description": "⚖️ 50-State Tier-1 Title Screen & 5-Pt Gate"},
    {"command": "tax", "description": "🧾 Maryland county tax bill & OTC status"},
    {"command": "offer", "description": "🎯 Maryland investor offer & bid calculator"},
    {"command": "save", "description": "💾 Save Maryland dossier to Obsidian wiki"},
    {"command": "sync", "description": "🔄 Auto-sync Maryland county OTC lists"},
    {"command": "import", "description": "📎 Import CSV/XLSX/PDF tax sale list"},
    {"command": "conejos", "description": "🏔 Conejos County, CO 2026 tax liens"},
    {"command": "gilpin", "description": "🏔 Gilpin County, CO 2026 tax liens"},
    {"command": "gunnison", "description": "🏔 Gunnison County, CO 2026 tax liens"},
    {"command": "fulton", "description": "🏛 Fulton County, IN sheriff sale parcels"},
    {"command": "5k", "description": "💵 Gunnison CO $5,000 budget bid plan"},
]


def register_telegram_bot_commands(token: str, session: Optional[requests.Session] = None) -> bool:
    """Register the native Telegram '/' slash-command menu via Bot API setMyCommands."""
    try:
        client = session or requests
        url = f"https://api.telegram.org/bot{token}/setMyCommands"
        resp = client.post(url, json={"commands": BOT_MENU_COMMANDS}, timeout=15)
        ok = (resp.status_code == 200 and resp.json().get("ok") is True)
        if ok:
            print(f"Registered {len(BOT_MENU_COMMANDS)} native Telegram menu commands via setMyCommands.")
        else:
            print(f"setMyCommands notice: HTTP {resp.status_code} {resp.text[:160]}")
        return ok
    except Exception as e:
        print(f"setMyCommands exception: {e}")
        return False


def format_bot_user_manual_html() -> str:
    """Comprehensive HTML Bot User Manual returned on /help, /start, /manual, /commands, /menu."""
    return (
        "📖 <b>BOT USER MANUAL — 50-STATE REAL ESTATE &amp; TAX SALE BOT</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <b>No State Switching Needed!</b> Just paste any U.S. street address (with city/state) OR an Arkansas APN, Illinois PIN, Colorado Account, or Maryland SDAT ID directly in chat.\n"
        "• <i>Tip:</i> Tap Telegram's <b>Menu (/)</b> button anytime to browse clickable commands!\n"
        "• <i>Bare APNs outside MD/AR/IL/CO:</i> Put the 2-letter state first (e.g. <code>/nc 1703688870</code>, <code>/nj 1111_3504_18</code>).\n\n"

        "🇺🇸 <b>1. BROWSE BY TAX SALE REGIME (50 STATES + DC | 3,143 COUNTIES)</b>\n"
        "• <code>/states</code> — Master 50-state hub + 12 Free Live GIS states (833 co / 169 CT towns) + 12 Non-Disclosure states\n"
        "• <code>/liens</code> — 🟢 <b>Tax Lien States (15 + DC):</b> FL, MD, IL, NJ, AZ, CO, IN, IA, WV, WY, etc.\n"
        "• <code>/deeds</code> — 🔵 <b>Pure Tax Deed States (18):</b> AR, NC, VA, WI, MN, CA, MI, NV, WA, etc.\n"
        "• <code>/redeemable</code> — 🟣 <b>Redeemable Deed States (8):</b> TX (25%/50%), GA (20%), TN (12%), DE, CT, etc.\n"
        "• <code>/hybrid</code> — 🟡 <b>Hybrid States (9):</b> PA, OH, SC, AL, LA, MO, NY, OK, MA\n\n"

        "📜 <b>2. STATE PLAYBOOKS &amp; DIRECT 2-LETTER LOOKUPS</b>\n"
        "• <code>/state TX</code> | <code>/state FL</code> | <code>/state NC</code> | <code>/state NJ</code> | <code>/state PA</code> — Full rules, statutory rate, redemption window, bidding format, platforms &amp; SOS link\n"
        "• <code>/&lt;st&gt;</code> — Fast 2-letter shortcuts: <code>/tx</code>, <code>/fl</code>, <code>/ga</code>, <code>/nc</code>, <code>/nj</code>, <code>/wi</code>, <code>/mn</code>, <code>/va</code>, <code>/wv</code>, <code>/in</code>, <code>/oh</code>, <code>/pa</code>, <code>/tn</code>, <code>/sc</code>, <code>/ca</code>\n"
        "• <code>/&lt;st&gt; &lt;Address or APN&gt;</code> — Direct live lookup (e.g. <code>/nc 100 Fayetteville St, Raleigh</code> or <code>/tx 1600 Congress Ave, Austin</code>)\n\n"

        "📊 <b>3. COMP REPORTS, OFFER MATRIX &amp; SHAREABLE LINKS (ALL 50 STATES)</b>\n"
        "• <code>/comp &lt;Address or APN&gt;</code> — Live GIS comps, FEMA flood, USFWS wetland, Seller Opening Offer &amp; MAO, Auction Max Bid, Buyer Wholesale/CFD pricing, State Regime rules &amp; <b>3 Web Links</b>:\n"
        "  1️⃣ <b>Investor Link:</b> Full internal numbers + owner skip-trace (keep private!)\n"
        "  2️⃣ <b>Buyer Link (<code>&amp;view=buyer</code>):</b> Hides MAO, spread, skip-trace &amp; tax-sale strategy\n"
        "  3️⃣ <b>Seller Link (<code>&amp;view=seller</code>):</b> Clean cash offer brief — hides resale spread\n"
        "• <code>/comp save &lt;Address or APN&gt;</code> — Generates report &amp; saves to Obsidian Wiki\n"
        "<b>Copy-Paste Examples:</b>\n"
        "• <code>/comp EWIN M:112 B:16 L:11</code> <i>(CT 169 Towns + Real Recorded Sales + SmartMLS M:B:L!)</i>\n"
        "• <code>/comp 100 Fayetteville St, Raleigh, NC 27601</code> <i>(NC OneMap + Comps)</i>\n"
        "• <code>/comp 125 W State St, Trenton, NJ 08608</code> <i>(NJGIN + Real Recorded Sales!)</i>\n"
        "• <code>/comp 218 Ferndale St N, Maplewood, MN 55119</code> <i>(MnGeo PRISM + Comps)</i>\n"
        "• <code>/comp 210 Martin Luther King Jr Blvd, Madison, WI 53703</code> <i>(WI GIS)</i>\n"
        "• <code>/comp 1600 Congress Ave, Austin, TX 78701</code> <i>(TX Redeemable 25%/50%)</i>\n"
        "• <code>/comp 145 Forest Rd, Glen Burnie, MD</code> or <code>/comp 354028781200</code> <i>(MD SDAT)</i>\n"
        "• <code>/comp 930-22597-000</code> <i>(AR 75-County GIS)</i>\n\n"

        "📞 <b>4. OWNER CONTACT, SKIP-TRACE &amp; TITLE CHECKLIST (ALL 50 STATES)</b>\n"
        "• <code>/contact &lt;Address or APN&gt;</code> <i>(aliases: <code>/skip</code>, <code>/owner</code>)</i> — Owner of record, absentee mailing address (auto-targets mailing city/state!), SOS LLC links, reverse-address lookup links, ready-to-send offer SMS, &amp; live phone/email via <code>TRACERFY_API_KEY</code>\n"
        "• <code>/deed [type]</code> — 5-Deed Protection Guide (General Warranty → Tax/Trustee), selection decision tree &amp; 5-point rule (e.g. <code>/deed quitclaim</code>, <code>/deed tax</code>)\n"
        "• <code>/checklist [Address/APN]</code> — Blank 5-pt pre-buy checklist, OR auto-filled live checklist for any U.S. parcel!\n"
        "• <code>/title &lt;Address/APN&gt; [deed:quitclaim|tax|special|warranty]</code> — <b>50-State Tier-1 Preliminary Title Screen</b> + auto-filled 5-pt gate + Recorder/Collector/Court/PACER links <i>(MD keeps deep Liber/Folio audit!)</i>\n"
        "• <i>Examples:</i> <code>/title EWIN M:112 B:16 L:11</code> | <code>/title 930-22597-000 deed:quitclaim</code> | <code>/checklist 145 Forest Rd, Glen Burnie MD</code>\n\n"

        "💎 <b>5. DEEP COUNTY ENGINES (AR, IL, CO, IN)</b>\n"
        "• <code>/ar</code> — Arkansas 75-county live GIS + POA/SID/sliver trap detector (<code>/sharp</code>, <code>/vanburen</code>, <code>/jefferson</code>, <code>/phillips</code>, <code>/mississippi</code>, <code>/benton</code>, <code>/garland</code>)\n"
        "• <code>/il</code> — Illinois 31 priority counties (<code>/cook</code>, <code>/dupage</code>, <code>/lake</code>, <code>/kane</code>, <code>/will</code>, <code>/peoria</code>, <code>/stclair</code>)\n"
        "• <code>/counties</code> — Active county export databases: <code>/conejos</code>, <code>/gilpin</code>, <code>/gunnison</code>, <code>/fulton</code>, <code>/5k</code>\n\n"

        "🦀 <b>6. MARYLAND SDAT, TITLE SEARCH &amp; OTC SUITE (MD-ONLY)</b>\n"
        "• <code>/lookup &lt;address/APN&gt;</code> — Full SDAT dossier, zoning &amp; deed history\n"
        "• <code>/title &lt;address/APN&gt;</code> — Now works in <b>ALL 50 states</b> (deep Liber/Folio in MD!)\n"
        "• <code>/tax &lt;address/APN&gt;</code> — County tax bill &amp; OTC lien status\n"
        "• <code>/offer &lt;address/APN&gt;</code> — Investor bidding &amp; offer math\n"
        "• <code>/save &lt;address/APN&gt;</code> — Save MD dossier to Obsidian Wiki\n"
        "• <code>/gradea</code> | <code>/gradeb</code> | <code>/gradec</code> | <code>/graded</code> | <code>/gradef</code> <i>(or <code>/grade</code> overview)</i> — Maryland OTC deals by Title Grade (supports <code>2</code> page, <code>all</code>, <code>low</code> LTV&lt;30%, or city filter e.g. <code>/gradeb Glen Burnie</code>)\n"
        "• <code>/deals [county]</code> — Top low-LTV OTC deals (e.g. <code>/deals Kent</code>, <code>/deals Anne Arundel</code>)\n"
        "• <code>/sync</code> — Live-crawl Maryland county websites for updated OTC lists\n"
        "• <code>/import &lt;url&gt; [County]</code> or 📎 <b>Drop any .csv / .xlsx / .pdf file</b> into chat to auto-index!"
    )


# ==================== BOT POLLING ENGINE ====================
def run_bot_loop(start_auto_sync: bool = True, send_startup_ping: bool = True):
    print("Starting Maryland Real Estate Research Telegram Bot...")
    print(f"Base Directory: {BASE_DIR}")

    BOT_STATE["started_at"] = BOT_STATE["started_at"] or time.time()
    BOT_STATE["last_poll_ts"] = time.time()

    if start_auto_sync:
        with _AUTO_SYNC_LOCK:
            if not BOT_STATE["auto_sync_started"]:
                sync_thread = threading.Thread(target=background_auto_sync_worker, daemon=True)
                sync_thread.start()
                BOT_STATE["auto_sync_started"] = True

    offset = None
    url_updates = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    url_delete_webhook = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteWebhook"

    session = requests.Session()
    session.headers.update({'User-Agent': 'MarylandRealEstateBot/3.0'})

    # Ensure no stale Telegram webhook blocks long-polling getUpdates
    try:
        wh_resp = session.post(url_delete_webhook, data={"drop_pending_updates": "false"}, timeout=15)
        if wh_resp.status_code == 200:
            print("Verified Telegram webhook cleared for long-polling.")
    except Exception as e:
        print(f"Webhook clear notice: {e}")

    # Populate Telegram's native "/" command menu picker for easy one-tap access
    register_telegram_bot_commands(BOT_TOKEN, session=session)

    if send_startup_ping:
        try:
            send_telegram_message(
                BOT_TOKEN,
                DEFAULT_CHAT_ID,
                "🚀 <b>50-State Real Estate &amp; Tax Sale Intelligence Bot Online!</b>\n"
                "• <b>📖 Full Guide &amp; Command Menu:</b> Send <code>/help</code> (or tap Telegram's <b>Menu (/)</b> button for all 31 clickable commands!)\n"
                "• <b>🇺🇸 50 States / 3,143 Counties:</b> 🟢 <code>/liens</code> | 🔵 <code>/deeds</code> | 🟣 <code>/redeemable</code> | 🟡 <code>/hybrid</code> | <code>/states</code> | <code>/state TX</code>\n"
                "• <b>📊 Comps &amp; Skip-Trace:</b> <code>/comp &lt;Address or APN&gt;</code> | <code>/contact &lt;Address or APN&gt;</code> <i>(MD exact house-# + city &amp; absentee mailing lookup updated!)</i>"
            )
        except Exception as e:
            print(f"Startup notification notice: {e}")

    while True:
        try:
            BOT_STATE["last_poll_ts"] = time.time()
            params = {"timeout": 25}
            if offset is not None:
                params["offset"] = offset

            resp = session.get(url_updates, params=params, timeout=35)
            if resp.status_code == 409:
                BOT_STATE["conflict_409_count"] += 1
                BOT_STATE["last_error"] = "HTTP 409 Conflict (another getUpdates instance is active)"
                if BOT_STATE["conflict_409_count"] in (1, 5) or BOT_STATE["conflict_409_count"] % 15 == 0:
                    print(
                        f"[Telegram 409 Conflict #{BOT_STATE['conflict_409_count']}] "
                        "Another bot poller is active with this token; backing off 20s."
                    )
                time.sleep(20)
                continue

            if resp.status_code != 200:
                BOT_STATE["last_error"] = f"HTTP {resp.status_code} from getUpdates"
                time.sleep(5)
                continue

            BOT_STATE["last_ok_ts"] = time.time()
            BOT_STATE["last_error"] = None

            data = resp.json()
            if not data.get("ok"):
                time.sleep(2)
                continue

            for item in data.get("result", []):
                offset = item["update_id"] + 1
                msg = item.get("message") or item.get("edited_message")
                if not msg:
                    continue

                chat_id = msg.get("chat", {}).get("id")

                # 1. Handle Document Uploads (CSV, XLSX, PDF, JSON OTC lists)
                doc = msg.get("document")
                if doc:
                    file_name = doc.get("file_name", "uploaded_list.csv")
                    file_id = doc.get("file_id")
                    caption = (msg.get("caption") or "").strip()
                    send_telegram_message(
                        BOT_TOKEN,
                        chat_id,
                        f"📥 *Downloading & Importing County OTC List:* `{file_name}`..."
                    )
                    local_file = download_telegram_document(BOT_TOKEN, file_id, file_name)
                    if not local_file:
                        send_telegram_message(BOT_TOKEN, chat_id, f"❌ Could not download `{file_name}` from Telegram.")
                        continue

                    imp_res = import_otc_file(local_file, county_hint=caption if caption else None, enrich_sdat=True)
                    if imp_res.get("status") == "success":
                        summary_msg = (
                            f"✅ *OTC LIST IMPORT COMPLETE*\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"📄 *File:* `{imp_res['file']}`\n"
                            f"🏛 *Counties:* {', '.join(imp_res['counties'])}\n"
                            f"📊 *Records Parsed:* **{imp_res['parsed_count']}**\n"
                            f"🆕 *New Liens Added:* **{imp_res['new_count']}**\n"
                            f"🔄 *Existing Updated:* **{imp_res['updated_count']}**\n"
                            f"🗂 *Total Master OTC Inventory:* **{imp_res['total_master_count']} parcels**\n"
                        )
                        g_add = imp_res.get("graded_additions", {})
                        if sum(g_add.values()) > 0:
                            summary_msg += f"📜 *SDAT Title Graded:* Grade A: **+{g_add.get('A', 0)}**, Grade B: **+{g_add.get('B', 0)}**\n"

                        top_picks = imp_res.get("top_picks", [])
                        if top_picks:
                            summary_msg += "\n🏆 *Top Low-LTV Deals in This Import:*\n"
                            for tp in top_picks[:5]:
                                summary_msg += (
                                    f"• `{tp['account_id']}` ({tp['county']}) — "
                                    f"Assessed: **${tp['assessed_value']:,.0f}** | Bid: **${tp['opening_bid']:,.2f}** (**{tp['ltv_pct']}% LTV**)\n"
                                )
                        send_telegram_message(BOT_TOKEN, chat_id, summary_msg)
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"⚠️ Import notice: {imp_res.get('message')}")
                    continue

                text = msg.get("text", "").strip()
                if not text:
                    continue

                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Received from {chat_id}: {text}")

                raw_cmd = text.split()[0] if text.split() else ""
                cmd = raw_cmd.lower().split("@")[0] if raw_cmd.startswith("/") else raw_cmd.lower()
                args = text[len(raw_cmd):].strip()

                if cmd in ["/start", "/help", "/manual", "/commands", "/menu"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_bot_user_manual_html())

                elif cmd in ["/states", "/50states", "/usa", "/us"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_all_50_states_overview_html())

                elif cmd in ["/liens", "/taxliens", "/taxlien"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_states_by_regime_html("tax_lien"))

                elif cmd in ["/deeds", "/taxdeeds", "/taxdeed"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_states_by_regime_html("tax_deed"))

                elif cmd in ["/deed", "/deedguide", "/deedtypes"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_deed_checklist_guide_html(args))

                elif cmd in ["/checklist", "/check", "/prebuy", "/gate"]:
                    _dq_low = (args or "").strip().lower()
                    _deed_tokens = {
                        "1", "2", "3", "4", "5", "gw", "gwd", "wd", "general", "warranty",
                        "sw", "swd", "lw", "lwd", "special", "limited", "grant",
                        "bs", "bsd", "bargain", "qc", "qcd", "quit", "quitclaim",
                        "tax", "trustee", "sheriff", "foreclosure", "auction", "treasurer",
                    }
                    if not args or _dq_low in _deed_tokens:
                        send_telegram_message(BOT_TOKEN, chat_id, format_deed_checklist_guide_html(args))
                    else:
                        cleaned_q, deed_hint = extract_deed_hint_from_query(args)
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            f"☑️ <i>Running Pre-Buy 5-Point Checklist &amp; Tier-1 Title Screen for:</i> <code>{html.escape(cleaned_q)}</code>..."
                        )
                        subj = _resolve_subject_parcel(cleaned_q)
                        if not subj:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ Could not locate parcel <code>{html.escape(cleaned_q)}</code>.\n"
                                "• <i>Send <code>/checklist</code> alone for the blank guide, or include full street + city + state / APN.</i>"
                            )
                        else:
                            nw_ts = analyze_nationwide_title(subj, deed_hint=deed_hint)
                            send_telegram_message(BOT_TOKEN, chat_id, format_nationwide_title_telegram_html(subj, nw_ts))

                elif cmd in ["/redeemable", "/redeem"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_states_by_regime_html("redeemable_deed"))

                elif cmd == "/hybrid":
                    send_telegram_message(BOT_TOKEN, chat_id, format_states_by_regime_html("hybrid"))

                elif cmd == "/state":
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_all_50_states_overview_html())
                    else:
                        # Check if args is purely a state name/code (e.g. "/state TX" or "/state North Carolina")
                        pure_st = normalize_state_code(args)
                        if pure_st:
                            send_telegram_message(BOT_TOKEN, chat_id, format_state_card_html(pure_st))
                        else:
                            parts = args.split(maxsplit=1)
                            st_try = normalize_state_code(parts[0])
                            if st_try and len(parts) > 1:
                                send_telegram_message(BOT_TOKEN, chat_id, f"🇺🇸 <i>Querying live {US_STATES_50[st_try]['name']} ({st_try}) GIS &amp; FEMA/NWI for:</i> <code>{parts[1]}</code>...")
                                nw_hits = search_nationwide_property(parts[1], state_override=st_try)
                                if nw_hits:
                                    send_telegram_message(BOT_TOKEN, chat_id, format_nationwide_dossier_html(nw_hits[0]))
                                else:
                                    send_telegram_message(BOT_TOKEN, chat_id, f"❌ Could not locate <code>{parts[1]}</code> in <b>{US_STATES_50[st_try]['name']}</b>.\n• <i>Tip: Include street + city + state (e.g. <code>/state {st_try} 100 Main St, City, {st_try}</code>).</i>")
                            else:
                                send_telegram_message(BOT_TOKEN, chat_id, f"❌ Unrecognized state <code>{args}</code>. Try <code>/state TX</code>, <code>/state FL</code>, <code>/state NC</code>, or <code>/states</code>.")

                elif cmd == "/counties":
                    send_telegram_message(BOT_TOKEN, chat_id, format_all_counties_overview_html())

                elif cmd in ["/lp", "/landportal"]:
                    if not args:
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            "🌐 <b>LAND PORTAL COMP-FIRST &amp; OFFER ANALYZER</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "Paste any <code>landportal.com/?property=...</code> link (or multiple links) to:\n"
                            "1️⃣ Decode FIPS + APN &amp; screen 5 Pre-Offer Deal Killers\n"
                            "2️⃣ Run live GIS comps &amp; calculate Opening Offer / Hard MAO / Exit Strategy\n"
                            "3️⃣ Pull $0-cost Owner, Mailing, Multi-Lot Holdings, Free Lookup Links &amp; 1-Seg ReplySmart SMS\n\n"
                            "<b>Examples:</b>\n"
                            "• <code>/lp https://landportal.com/?property=...</code>\n"
                            "• <code>/lp https://landportal.com/?property=... 50 Erwin Pl New Britain CT</code>\n"
                            "• <code>/lp NBRI M:C6D B:198</code>"
                        )
                    else:
                        lp_urls = re.findall(r"https?://(?:www\.)?landportal\.com[^\s<>\"']+", args, re.I)
                        targets = lp_urls[:5] if len(lp_urls) > 1 else [args]
                        for tq in targets:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"🌐 <i>Running Comp-First Land Portal analysis ($0 paid API) for:</i> <code>{tq[:90]}</code>..."
                            )
                            lp_res = analyze_landportal_link(tq)
                            send_telegram_message(BOT_TOKEN, chat_id, format_landportal_telegram_html(lp_res))

                elif cmd in ["/comp", "/comps"]:
                    if not args:
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            "📊 <b>AUTOMATED COMP &amp; OFFER REPORT GENERATOR</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "Generate live GIS comps, Seller Offer MAO, Buyer Wholesale/CFD pricing, and clean <b>Shareable Buyer &amp; Seller Web Links</b>!\n\n"
                            "<b>Examples:</b>\n"
                            "• <code>/comp 3809 Chestnut Grove Rd, Keedysville MD</code>\n"
                            "• <code>/comp 930-22597-000</code> (Pine Bluff, AR)\n"
                            "• <code>/comp 888-00040-000</code> (Sharp Co, AR)\n"
                            "• <code>/comp 4400-08110-0000</code> (Fairfield Bay, AR)\n"
                            "• <code>/comp save 930-22597-000</code> (Saves report to Obsidian Wiki!)"
                        )
                    else:
                        save_flag = False
                        comp_q = args
                        if comp_q.lower().startswith("save "):
                            save_flag = True
                            comp_q = comp_q[5:].strip()
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            f"📊 <i>Generating live GIS Comp &amp; Offer Report for:</i> <code>{comp_q}</code>..."
                        )
                        rep = generate_comp_report(comp_q, allow_paid_api=is_authorized_paid_chat(chat_id))
                        if not rep:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ Could not locate parcel <code>{comp_q}</code> for comp report.\n"
                                f"• <i>Try an exact APN (AR/IL/CO/MD) or full Maryland street address.</i>"
                            )
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, format_comp_telegram_html(rep))
                            if save_flag:
                                try:
                                    saved_fp = save_comp_report_to_obsidian(rep)
                                    send_telegram_message(
                                        BOT_TOKEN,
                                        chat_id,
                                        f"💾 <b>Comp Report Saved to Obsidian!</b>\n• File: <code>{os.path.basename(saved_fp)}</code>"
                                    )
                                except Exception as se:
                                    send_telegram_message(BOT_TOKEN, chat_id, f"⚠️ Report generated, but could not save locally: {se}")

                elif cmd in ["/contact", "/skip", "/skiptrace", "/owner"]:
                    if not args:
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            "📞 <b>OWNER CONTACT &amp; SKIP-TRACE LOOKUP</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "Pull Owner of Record, Mailing Address, LLC Registry / 1-Click Lookup links, ready-to-send SMS offer script, and <b>live Phone/Email via Tracerfy API</b> (<code>TRACERFY_API_KEY</code>).\n\n"
                            "<b>Examples:</b>\n"
                            "• <code>/contact 2208008388</code> (MD SDAT Account)\n"
                            "• <code>/contact 3809 Chestnut Grove Rd, Keedysville MD</code>\n"
                            "• <code>/contact 930-22597-000</code> (Pine Bluff, AR)\n"
                            "• <code>/contact 888-00040-000</code> (Sharp Co, AR)"
                        )
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"📞 <i>Pulling owner contact &amp; skip-trace intel for:</i> <code>{args}</code>...")
                        subj = _resolve_subject_parcel(args)
                        if not subj:
                            send_telegram_message(BOT_TOKEN, chat_id, f"❌ Parcel not found for <code>{args}</code>. Try an exact APN, SDAT Account ID, or full street address.")
                        else:
                            ct = get_owner_contact_intel(
                                owner_name=subj.get("owner", ""),
                                apn=subj.get("apn", ""),
                                county=subj.get("county", ""),
                                state=subj.get("state", ""),
                                address=subj.get("address", ""),
                                city=subj.get("city", ""),
                                zipcode=subj.get("zip", ""),
                                mailing_address=subj.get("mailing_address", ""),
                                is_absentee=bool(subj.get("is_absentee", False)),
                                allow_paid_api=is_authorized_paid_chat(chat_id),
                            )
                            send_telegram_message(BOT_TOKEN, chat_id, format_standalone_contact_telegram_html(subj, ct))

                elif cmd in ["/ar", "/arkansas"]:
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_arkansas_overview_html())
                    else:
                        ar_only = normalize_ar_county(args)
                        # Check if args is purely a county/resort name with no APN/address/owner following it
                        args_stripped = re.sub(r"\b(county|co\.?|ar|arkansas)\b", "", args, flags=re.I).strip(" ,.-")
                        is_pure_ar_county = bool(ar_only and ar_only in AR_COUNTIES_75 and (
                            re.sub(r"[^a-z]", "", args_stripped.lower()) in (ar_only, "fairfieldbay", "cherokeevillage", "horseshoebend", "pinebluff", "westhelena", "blytheville", "bellavista", "hotsprings", "hotspringsvillage", "littlerock")
                        ))
                        if is_pure_ar_county:
                            send_telegram_message(BOT_TOKEN, chat_id, format_arkansas_county_card_html(ar_only))
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, f"💎 <i>Querying live Arkansas Statewide GIS + FEMA/NWI for:</i> <code>{args}</code>...")
                            ar_hits = search_arkansas_parcel(args)
                            if ar_hits:
                                for ah in ar_hits[:3]:
                                    send_telegram_message(BOT_TOKEN, chat_id, format_arkansas_dossier_html(ah))
                            else:
                                send_telegram_message(
                                    BOT_TOKEN,
                                    chat_id,
                                    f"❌ No Arkansas parcel found matching <code>{args}</code>.\n"
                                    f"• <i>Tip: Send any AR APN (e.g. <code>930-22597-000</code>, <code>888-00040-000</code>, <code>4400-08110-0000</code>), county + street, or <code>/ar</code> for all 75 counties.</i>"
                                )

                elif cmd.startswith("/") and normalize_ar_county(cmd.lstrip("/")) in AR_STANDALONE_SLASH_COUNTIES and normalize_il_county(cmd.lstrip("/")) not in IL_COUNTIES_31:
                    ar_ck = normalize_ar_county(cmd.lstrip("/"))
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_arkansas_county_card_html(ar_ck))
                    else:
                        c_meta = AR_COUNTIES_75[ar_ck]
                        send_telegram_message(BOT_TOKEN, chat_id, f"💎 <i>Querying live {c_meta['name']} County, AR GIS + FEMA/NWI for:</i> <code>{args}</code>...")
                        ar_hits = search_arkansas_parcel(args, county_override=ar_ck)
                        if ar_hits:
                            for ah in ar_hits[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_arkansas_dossier_html(ah))
                        else:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ No {c_meta['name']} County, AR parcel found matching <code>{args}</code>.\n"
                                f"• <i>Try an APN (e.g. <code>888-00040-000</code>), street name, or owner name.</i>"
                            )

                elif cmd in ["/il", "/illinois"]:
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_illinois_overview_html())
                    else:
                        # Check if args is purely a county name (e.g. "/il dupage" or "/il St Clair")
                        il_only = normalize_il_county(args)
                        if il_only and il_only in IL_COUNTIES_31:
                            send_telegram_message(BOT_TOKEN, chat_id, format_illinois_county_card_html(il_only))
                        else:
                            il_hits = search_illinois_parcel(args)
                            if il_hits:
                                for ih in il_hits[:3]:
                                    send_telegram_message(BOT_TOKEN, chat_id, format_illinois_dossier_html(ih))
                            else:
                                send_telegram_message(
                                    BOT_TOKEN,
                                    chat_id,
                                    f"❌ No Illinois parcel found matching <code>{args}</code>.\n"
                                    f"• <i>Tip: Include county + PIN (e.g. <code>/dupage 06-15-117-021</code> or <code>/cook 33-31-402-022-0000</code>), or send <code>/il</code> for all 31 counties.</i>"
                                )

                elif cmd.startswith("/") and normalize_il_county(cmd.lstrip("/")) in IL_COUNTIES_31:
                    il_ck = normalize_il_county(cmd.lstrip("/"))
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_illinois_county_card_html(il_ck))
                    else:
                        il_hits = search_illinois_parcel(args, county_override=il_ck)
                        if il_hits:
                            for ih in il_hits[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_illinois_dossier_html(ih))
                        else:
                            c_meta = IL_COUNTIES_31[il_ck]
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ No {c_meta['name']} County, IL parcel found matching <code>{args}</code>.\n"
                                f"• <i>Expected PIN format: <code>{c_meta['pin_example']}</code> (or try a street name/owner).</i>"
                            )

                elif cmd in ["/5k", "/budget"]:
                    send_telegram_message(BOT_TOKEN, chat_id, format_gunnison_5k_budget())

                elif cmd == "/conejos":
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_county_summary_html("conejos"))
                    else:
                        c_matches = search_parcel_intelligent(args, county_override="conejos")
                        if c_matches:
                            for cm in c_matches[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_parcel_dossier_html(cm))
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, f"❌ No Conejos County, CO parcel found matching <code>{args}</code>.")

                elif cmd == "/fulton":
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_county_summary_html("fulton"))
                    else:
                        f_matches = search_parcel_intelligent(args, county_override="fulton")
                        if f_matches:
                            for fm in f_matches[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_parcel_dossier_html(fm))
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, f"❌ No Fulton County, IN parcel found matching <code>{args}</code>.")

                elif cmd == "/gunnison":
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_gunnison_summary())
                    else:
                        g_matches = search_gunnison_parcel(args)
                        if g_matches:
                            for gp in g_matches[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_gunnison_card(gp))
                        else:
                            ms_g = search_parcel_intelligent(args, county_override="gunnison")
                            if ms_g:
                                for gp in ms_g[:3]:
                                    send_telegram_message(BOT_TOKEN, chat_id, format_parcel_dossier_html(gp))
                            else:
                                send_telegram_message(BOT_TOKEN, chat_id, f"❌ No Gunnison County 2026 tax lien parcel found matching `{args}`.")

                elif cmd == "/gilpin":
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_gilpin_summary())
                    else:
                        gp_matches = search_gilpin_parcel(args)
                        if gp_matches:
                            for gip in gp_matches[:3]:
                                send_telegram_message(BOT_TOKEN, chat_id, format_gilpin_card(gip))
                        else:
                            ms_gp = search_parcel_intelligent(args, county_override="gilpin")
                            if ms_gp:
                                for gip in ms_gp[:3]:
                                    send_telegram_message(BOT_TOKEN, chat_id, format_parcel_dossier_html(gip))
                            else:
                                send_telegram_message(BOT_TOKEN, chat_id, f"❌ No Gilpin County 2026 tax lien parcel found matching `{args}`.")

                elif cmd.startswith("/") and len(cmd) == 3 and cmd[1:].upper() in US_STATES_50 and cmd not in ("/ar", "/il"):
                    st_code = cmd[1:].upper()
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_state_card_html(st_code))
                    elif st_code == "MD":
                        send_telegram_message(BOT_TOKEN, chat_id, f"🔍 *Searching Maryland SDAT for:* `{args}`...")
                        results = search_maryland_property(args)
                        if results:
                            for prop in results[:2]:
                                tax_res = inspect_property_tax_status(prop)
                                send_telegram_message(BOT_TOKEN, chat_id, format_property_card(prop, tax_res))
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, f"❌ No Maryland property found matching `{args}`.")
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"🇺🇸 <i>Querying live {US_STATES_50[st_code]['name']} ({st_code}) GIS &amp; FEMA/NWI for:</i> <code>{args}</code>...")
                        nw_hits = search_nationwide_property(args, state_override=st_code)
                        if nw_hits:
                            send_telegram_message(BOT_TOKEN, chat_id, format_nationwide_dossier_html(nw_hits[0]))
                        else:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ Could not locate <code>{args}</code> in <b>{US_STATES_50[st_code]['name']}</b>.\n"
                                f"• <i>Try a full street address (e.g. <code>/{st_code.lower()} 100 Main St, City</code>) or <code>/state {st_code}</code> for statutory rules.</i>"
                            )

                elif cmd in ["/gradea", "/gradeb", "/gradec", "/graded", "/gradef", "/grade_a", "/grade_b", "/grade_c", "/grade_d", "/grade_f"]:
                    ltr = cmd[-1].upper()
                    send_telegram_message(BOT_TOKEN, chat_id, format_grade_summary(ltr, args))

                elif cmd in ["/grade", "/grades"]:
                    if not args:
                        send_telegram_message(BOT_TOKEN, chat_id, format_grade_overview_html())
                    else:
                        g_parts = args.strip().split(maxsplit=1)
                        g_ltr = g_parts[0].upper()
                        g_rest = g_parts[1] if len(g_parts) > 1 else ""
                        if g_ltr in ("A", "B", "C", "D", "F"):
                            send_telegram_message(BOT_TOKEN, chat_id, format_grade_summary(g_ltr, g_rest))
                        else:
                            send_telegram_message(BOT_TOKEN, chat_id, format_grade_overview_html())

                elif cmd == "/deals":
                    send_telegram_message(BOT_TOKEN, chat_id, format_top_deals_by_county(args))

                elif cmd == "/sync":
                    send_telegram_message(
                        BOT_TOKEN,
                        chat_id,
                        "🔄 *Crawling Maryland County Tax Sale Websites & DocumentCenters for updated OTC lists...*"
                    )
                    report = sync_all_county_websites()
                    sync_msg = (
                        f"✅ *COUNTY WEBSITE OTC AUTO-SYNC COMPLETE*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🕒 *Timestamp:* `{report.get('last_sync')}`\n"
                        f"🏛 *County Portals Scanned:* **{report.get('portals_checked')}**\n"
                        f"📥 *OTC Files Pulled:* **{report.get('files_downloaded')}**\n"
                        f"🆕 *New Liens Added:* **{report.get('new_liens_added')}**\n"
                        f"🔄 *Existing Liens Refreshed:* **{report.get('liens_updated')}**\n"
                        f"🗂 *Total Active Master Inventory:* **{report.get('total_master_liens')} parcels**\n"
                        f"📍 *Active Jurisdictions:* {', '.join(report.get('counties_active', []))}\n"
                    )
                    send_telegram_message(BOT_TOKEN, chat_id, sync_msg)

                elif cmd == "/import":
                    if not args:
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            "📎 *How to Import an OTC List:*\n"
                            "1️⃣ Simply attach/upload any `.csv`, `.xlsx`, or `.pdf` file directly into this Telegram chat (add the county name in the caption if needed).\n"
                            "2️⃣ Or send `/import <direct_file_url> [County Name]`."
                        )
                    else:
                        parts = args.split(maxsplit=1)
                        url_target = parts[0]
                        county_hint = parts[1] if len(parts) > 1 else None
                        send_telegram_message(BOT_TOKEN, chat_id, f"🌐 *Downloading OTC list from:* `{url_target}`...")
                        try:
                            r_dl = requests.get(url_target, timeout=25)
                            fname = os.path.basename(urllib.parse.urlparse(url_target).path) or "remote_otc.pdf"
                            if not any(fname.lower().endswith(e) for e in [".pdf", ".csv", ".xlsx", ".xls", ".json"]):
                                fname += ".pdf"
                            dest = os.path.join(UPLOADS_DIR, f"{int(time.time())}_{fname}")
                            with open(dest, "wb") as f:
                                f.write(r_dl.content)
                            imp_res = import_otc_file(dest, county_hint=county_hint, enrich_sdat=True)
                            if imp_res.get("status") == "success":
                                send_telegram_message(
                                    BOT_TOKEN,
                                    chat_id,
                                    f"✅ Imported **{imp_res['parsed_count']}** records ({imp_res['new_count']} new, {imp_res['updated_count']} updated). "
                                    f"Master total: **{imp_res['total_master_count']}** parcels."
                                )
                            else:
                                send_telegram_message(BOT_TOKEN, chat_id, f"⚠️ {imp_res.get('message')}")
                        except Exception as e:
                            send_telegram_message(BOT_TOKEN, chat_id, f"❌ Failed to import URL: {e}")

                elif cmd in ["/title", "/titlesearch", "/chain"]:
                    if not args:
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            "📜 <b>50-STATE TIER-1 PRELIMINARY TITLE SCREEN &amp; 5-PT CHECKLIST</b>\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "Checks public deed Book/Page, transfer history, entity complexity, sliver/FEMA/wetland buildability, <b>auto-fills the 5-point pre-buy checklist</b>, and gives 1-tap links to Recorder, Tax Collector, Courts &amp; PACER.\n\n"
                            "<b>Examples:</b>\n"
                            "• <code>/title 145 Forest Rd, Glen Burnie, MD</code> <i>(Deep MD Liber/Folio + checklist)</i>\n"
                            "• <code>/title EWIN M:112 B:16 L:11</code> <i>(CT 169 towns)</i>\n"
                            "• <code>/title 930-22597-000 deed:quitclaim</code> <i>(AR + simulate Quitclaim risk)</i>\n"
                            "• <code>/title 125 W State St, Trenton, NJ 08608</code> <i>(NJGIN)</i>\n"
                            "• <code>/title 100 Fayetteville St, Raleigh, NC 27601 deed:warranty</code>\n"
                            "• <code>/title 1600 Congress Ave, Austin, TX 78701 deed:tax</code>\n\n"
                            "<i>Optional deed hints:</i> <code>deed:warranty</code> · <code>deed:special</code> · <code>deed:bargain</code> · <code>deed:quitclaim</code> · <code>deed:tax</code>\n"
                            "<i>Send</i> <code>/deed</code> <i>for the 5-deed protection guide.</i>"
                        )
                    else:
                        cleaned_q, deed_hint = extract_deed_hint_from_query(args)
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            f"📜 <i>Running Tier-1 Preliminary Title Screen &amp; 5-Pt Checklist for:</i> <code>{html.escape(cleaned_q)}</code>..."
                        )
                        subj = _resolve_subject_parcel(cleaned_q)
                        if subj and subj.get("state") == "MD" and not deed_hint:
                            md_hits = search_maryland_property(subj.get("apn") or cleaned_q)
                            if md_hits:
                                prop = md_hits[0]
                                tax_res = inspect_property_tax_status(prop)
                                title_res = analyze_maryland_title(prop, tax_res)
                                nw_ts = analyze_nationwide_title(subj, tax_info=tax_res)
                                title_card = (
                                    format_title_telegram_card(prop, title_res)
                                    + "\n\n"
                                    + format_compact_checklist_telegram_md(nw_ts, q_hint=str(prop.get("account_id") or ""))
                                )
                                send_telegram_message(BOT_TOKEN, chat_id, title_card)
                            else:
                                nw_ts = analyze_nationwide_title(subj)
                                send_telegram_message(BOT_TOKEN, chat_id, format_nationwide_title_telegram_html(subj, nw_ts))
                        elif subj:
                            nw_ts = analyze_nationwide_title(subj, deed_hint=deed_hint)
                            send_telegram_message(BOT_TOKEN, chat_id, format_nationwide_title_telegram_html(subj, nw_ts))
                        else:
                            send_telegram_message(
                                BOT_TOKEN,
                                chat_id,
                                f"❌ Property <code>{html.escape(cleaned_q)}</code> not found for title screen.\n"
                                "• <i>Include full street + city + state, CT M:B:L (e.g. <code>EWIN M:112 B:16 L:11</code>), or exact MD/AR/IL/CO APN.</i>"
                            )

                elif cmd in ["/lookup", "/parcel", "/search"] or (not cmd.startswith("/") and len(text) > 3):
                    query = args if cmd.startswith("/") else text
                    # 0. Auto-route pasted bare Land Portal URLs straight to Comp-First /lp analyzer ($0 paid API!)
                    if "landportal.com" in query.lower():
                        lp_urls = re.findall(r"https?://(?:www\.)?landportal\.com[^\s<>\"']+", query, re.I)
                        targets = lp_urls[:5] if len(lp_urls) > 1 else [query]
                        for tq in targets:
                            send_telegram_message(BOT_TOKEN, chat_id, f"🌐 <i>Running Comp-First Land Portal analysis ($0 paid API)...</i>")
                            lp_res = analyze_landportal_link(tq)
                            send_telegram_message(BOT_TOKEN, chat_id, format_landportal_telegram_html(lp_res))
                        continue
                    county_hint, state_hint, cleaned_q = parse_query_intent(query)

                    # 1. Intelligent Multi-State / Multi-County Search (Conejos CO, Gilpin CO, Gunnison CO, Fulton IN, + Live Portals)
                    ms_matches = search_parcel_intelligent(query)
                    if ms_matches:
                        for m in ms_matches[:3]:
                            c_low = str(m.get("county") or "").lower()
                            if c_low == "gunnison" and m.get("parcel_number"):
                                send_telegram_message(BOT_TOKEN, chat_id, format_gunnison_card(m))
                            elif c_low == "gilpin" and m.get("rec_proxy") is not None:
                                send_telegram_message(BOT_TOKEN, chat_id, format_gilpin_card(m))
                            else:
                                send_telegram_message(BOT_TOKEN, chat_id, format_parcel_dossier_html(m))
                        continue

                    # 2. Prevent Arkansas/Illinois/Colorado/Indiana parcel IDs or county queries from falsely routing to Maryland SDAT
                    if is_non_maryland_parcel_pattern(cleaned_q, county_hint=county_hint, state_hint=state_hint):
                        target_label = f"{county_hint.title()} County, {state_hint}" if county_hint else "Arkansas / Illinois / Colorado / Indiana County Tax & GIS Portals"
                        send_telegram_message(
                            BOT_TOKEN,
                            chat_id,
                            f"❌ <b>No property record found for</b> <code>{query}</code> in <b>{target_label}</b>.\n"
                            f"• <i>Checked live Arkansas (75 counties), Illinois (31 counties), Colorado (Conejos, Gilpin, Gunnison + GIS), and Indiana portals.</i>\n"
                            f"• <i>Tip: Send</i> <code>/ar</code> <i>for Arkansas,</i> <code>/il</code> <i>for Illinois,</i> <code>/counties</code> <i>for all states, or specify</i> <code>&lt;County&gt; &lt;APN/PIN&gt;</code>."
                        )
                        continue

                    # 3. Otherwise, query Maryland SDAT & Maryland County OTC Databases
                    send_telegram_message(BOT_TOKEN, chat_id, f"🔍 *Searching Maryland SDAT & County Databases for:* `{query}`...")

                    results = search_maryland_property(query)
                    if not results:
                        send_telegram_message(BOT_TOKEN, chat_id, f"❌ No property records found for `{query}` in Multi-State County Exports or Maryland SDAT.\n_Check parcel # / street spelling, or send `/counties`._")
                    else:
                        for prop in results[:2]:
                            tax_res = inspect_property_tax_status(prop)
                            card = format_property_card(prop, tax_res, allow_paid_api=is_authorized_paid_chat(chat_id))
                            send_telegram_message(BOT_TOKEN, chat_id, card)

                elif cmd == "/tax":
                    query = args if args else text
                    send_telegram_message(BOT_TOKEN, chat_id, f"🔍 *Inspecting County Tax Portal for:* `{query}`...")
                    results = search_maryland_property(query)
                    if results:
                        prop = results[0]
                        tax_res = inspect_property_tax_status(prop)
                        owner = tax_res.get("owner_of_record", "N/A")
                        bills = tax_res.get("recent_bills", [])

                        tax_msg = f"🧾 *COUNTY PROPERTY TAX REPORT*\n━━━━━━━━━━━━━━━━━━━━━\n"
                        tax_msg += f"📍 *Property:* `{prop.get('address')}, {prop.get('city')} MD`\n"
                        tax_msg += f"🏷 *Parcel ID:* `{tax_res.get('parcel_id')}`\n"
                        tax_msg += f"👤 *Billed Owner:* `{owner}`\n"
                        tax_msg += f"🏛 *Jurisdiction:* {tax_res.get('county')}\n\n"
                        if tax_res.get("tax_sale_flag"):
                            tax_msg += f"🔥 *OTC STATUS:* {tax_res.get('action_note')}\n"
                            tax_msg += f"💰 *Lien Amount:* **${float(tax_res.get('total_lien_due') or 0):,.2f}** (LTV: **{tax_res.get('ltv_pct')}%**)\n\n"
                        if bills:
                            tax_msg += "*Recent Tax Billing Records:*\n"
                            for b in bills:
                                tax_msg += f"• Tax Year {b.get('tax_year')}: `{b.get('bill_type')}` - {b.get('owner')}\n"
                        elif not tax_res.get("tax_sale_flag"):
                            tax_msg += "• No delinquent tax lien sales currently flagged.\n"
                        tax_msg += f"\n🔗 [Open County Tax Portal]({tax_res.get('portal_url', '')})"
                        send_telegram_message(BOT_TOKEN, chat_id, tax_msg)
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"❌ Property `{query}` not found.")

                elif cmd == "/offer":
                    query = args if args else text
                    results = search_maryland_property(query)
                    if results:
                        prop = results[0]
                        tax_res = inspect_property_tax_status(prop)
                        offer_msg = format_offer_analysis(prop, tax_res)
                        send_telegram_message(BOT_TOKEN, chat_id, offer_msg)
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"❌ Property `{query}` not found.")

                elif cmd == "/save":
                    query = args if args else text
                    results = search_maryland_property(query)
                    if results:
                        prop = results[0]
                        tax_res = inspect_property_tax_status(prop)
                        saved_path = save_property_to_wiki(prop, tax_res)
                        send_telegram_message(BOT_TOKEN, chat_id, f"💾 *Saved to Obsidian Wiki!*\n• File: `{os.path.basename(saved_path)}`\n• Updated `index.md` & `log.md`")
                    else:
                        send_telegram_message(BOT_TOKEN, chat_id, f"❌ Property `{query}` not found to save.")

        except (requests.exceptions.ReadTimeout, requests.exceptions.Timeout):
            continue
        except (requests.exceptions.ConnectionError, requests.exceptions.RequestException) as e:
            print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Network notice in polling loop: {e}. Reconnecting in 5s...")
            time.sleep(5)
        except Exception as e:
            print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Unexpected error in bot loop: {e}")
            time.sleep(3)


if __name__ == "__main__":
    try:
        run_bot_loop()
    except Exception as e:
        import traceback
        trace = traceback.format_exc()
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] FATAL BOT CRASH:\n{trace}\n")
        print(f"Fatal crash: {e}")
