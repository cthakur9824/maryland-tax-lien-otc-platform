"""
Owner Contact & Skip-Trace Intelligence Engine (TCPA-Compliant, Sanctioned APIs Only)
Zero anti-bot scraping. Combines:
  1. FREE Built-In Owner Intel (Always Active):
     - Exact Owner of Record & Tax Mailing Address from County GIS / MD SDAT
     - Automatic Individual vs. LLC / Trust / Estate classifier
     - Smart Name Parser (handles county 'LAST FIRST M' & 'LAST, FIRST' formats)
     - Direct State Secretary of State (SOS) Business Registry links for LLC/Corp piercing
     - Direct 1-click browser verification links (never auto-scraped)
     - Ready-to-send Landsswap LLC SMS/Direct-Mail offer script
  2. LIVE AUTOMATED PHONE & EMAIL SKIP-TRACING (Pluggable Sanctioned APIs):
     - Primary: Tracerfy API (`TRACERFY_API_KEY` env var — $0.02-$0.04/hit, $0 on misses, no monthly fee!)
       Supports BOTH Address Lookup (`/v1/api/trace/lookup/`) AND Vacant Parcel APN Lookup (`/v1/api/trace/parcel/lookup/`)!
     - Secondary: BatchData API (`BATCHDATA_API_KEY` env var)
     - Built-in disk + memory cache (`scratch/skip_trace_cache.json`) so repeat `/comp` queries never double-bill!

PRIVACY RULE: Never expose skip-traced personal phones/emails on public `view=buyer` or `view=seller` share links!
"""

import os
import re
import json
import html
import time
import urllib.parse
import requests
from typing import Dict, Any, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(BASE_DIR, "scratch", "skip_trace_cache.json")

TRACERFY_ADDRESS_URL = "https://tracerfy.com/v1/api/trace/lookup/"
TRACERFY_PARCEL_URL = "https://tracerfy.com/v1/api/trace/parcel/lookup/"

ENTITY_KEYWORDS = (
    "LLC", "L.L.C", "INC", "CORP", "LTD", "LP", "L.P", "LLP", "TRUST", "ESTATE",
    "PROPERTIES", "HOLDINGS", "INVESTMENT", "INVESTMENTS", "CAPITAL", "GROUP",
    "PARTNERS", "BANK", "COUNTY", "CITY OF", "STATE OF", "COMMISSIONER", "ASSOCIATION",
    "CHURCH", "MINISTRIES", "FOUNDATION", "HOA", "POA", "COOPERATIVE", "SOLUTIONS",
    "VENTURES", "ENTERPRISES", "REALTY", "DEVELOPMENT", "BUILDERS", "MANAGEMENT",
)

STATE_SOS_URLS = {
    "MD": "https://egov.maryland.gov/BusinessExpress/EntitySearch",
    "AR": "https://www.sos.arkansas.gov/corps/search_all.php",
    "IL": "https://apps.ilsos.gov/businessentitysearch/",
    "CO": "https://www.sos.state.co.us/biz/BusinessEntityCriteriaExt.do",
    "IN": "https://bsd.sos.in.gov/publicbusinesssearch",
    "MN": "https://mblsportal.sos.mn.gov/Business/Search",
    "VA": "https://cis.scc.virginia.gov/EntitySearch/Index",
    "DE": "https://icis.corp.delaware.gov/ecorp/entitysearch/namesearch.aspx",
    "NJ": "https://www.njportal.com/DOR/BusinessNameSearch/",
}

_MEM_CACHE: Dict[str, Dict[str, Any]] = {}


def _load_cache() -> Dict[str, Dict[str, Any]]:
    global _MEM_CACHE
    if _MEM_CACHE:
        return _MEM_CACHE
    try:
        if os.path.exists(CACHE_PATH):
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    _MEM_CACHE = data
    except Exception:
        _MEM_CACHE = {}
    return _MEM_CACHE


def _save_cache() -> None:
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(_MEM_CACHE, f, indent=2)
    except Exception:
        pass


def classify_and_parse_owner(raw_owner: str) -> Dict[str, Any]:
    """Classify owner as Individual vs. LLC/Entity/Government and extract clean First/Last name."""
    name = re.sub(r"\s+", " ", str(raw_owner or "")).strip()
    name_clean = re.sub(r"\(CERT\)", "", name, flags=re.I).strip(" ,;-")
    upper = name_clean.upper()

    if not upper or upper in ("N/A", "NONE", "UNKNOWN", "SEE SDAT", "0"):
        return {
            "raw": name,
            "clean_name": "Unknown Owner",
            "entity_type": "Unknown",
            "is_entity": False,
            "first_name": "",
            "last_name": "",
            "search_name": "",
        }

    is_gov = any(k in upper for k in ("STATE OF", "CITY OF", "COUNTY OF", "COMMISSIONER", "FORFEITED LANDS", "UNITED STATES"))
    if is_gov:
        return {
            "raw": name,
            "clean_name": name_clean,
            "entity_type": "Government / Tax-Forfeited",
            "is_entity": True,
            "first_name": "",
            "last_name": "",
            "search_name": name_clean,
        }

    is_entity = any(re.search(rf"\b{re.escape(k)}\b", upper) for k in ENTITY_KEYWORDS)
    if is_entity:
        etype = "Trust / Estate" if ("TRUST" in upper or "ESTATE" in upper) else "LLC / Business Entity"
        return {
            "raw": name,
            "clean_name": name_clean,
            "entity_type": etype,
            "is_entity": True,
            "first_name": "",
            "last_name": "",
            "search_name": name_clean,
        }

    # Individual name normalization (county GIS often uses "LAST, FIRST M" or "LAST FIRST M" or "LAST/FIRST")
    primary = re.split(r"\s*(?:&|\bAND\b|\bET\s*AL\b|\bETAL\b)\s*", name_clean, maxsplit=1, flags=re.I)[0].strip(" ,;")
    first, last = "", ""
    if "," in primary:
        parts = [p.strip() for p in primary.split(",", 1)]
        last = parts[0]
        first = parts[1].split()[0] if parts[1] else ""
    elif "/" in primary:
        parts = [p.strip() for p in primary.split("/", 1)]
        last = parts[0]
        first = parts[1].split()[0] if parts[1] else ""
    else:
        tokens = primary.split()
        if len(tokens) >= 2:
            # County assessor rolls (AR/CO/MD) frequently store "SALAZAR JESSICA R" (LAST FIRST M)
            # Detect trailing single-letter middle initial -> LAST FIRST M
            if len(tokens) == 3 and len(tokens[2].rstrip(".")) == 1:
                last, first = tokens[0], tokens[1]
            elif primary.isupper() and len(tokens) == 2:
                # Most uppercase county tax rolls use LAST FIRST
                last, first = tokens[0], tokens[1]
            else:
                first, last = tokens[0], tokens[-1]
        elif tokens:
            last = tokens[0]

    search_name = f"{first} {last}".strip() or primary
    return {
        "raw": name,
        "clean_name": name_clean,
        "entity_type": "Individual",
        "is_entity": False,
        "first_name": first.title(),
        "last_name": last.title(),
        "search_name": search_name.title(),
    }


def _extract_phones_and_emails(payload: Any) -> Dict[str, List[Dict[str, str]]]:
    """Recursively normalize phone & email structures returned by Tracerfy / BatchData JSON."""
    phones: List[Dict[str, str]] = []
    emails: List[str] = []
    seen_p = set()
    seen_e = set()

    def _add_phone(num: Any, ptype: str = "Phone", dnc: Any = None):
        s = re.sub(r"[^0-9]", "", str(num or ""))
        if len(s) == 11 and s.startswith("1"):
            s = s[1:]
        if len(s) != 10 or s in seen_p:
            return
        seen_p.add(s)
        fmt = f"({s[:3]}) {s[3:6]}-{s[6:]}"
        phones.append({
            "number": fmt,
            "raw": s,
            "type": str(ptype or "Phone").title(),
            "dnc": bool(dnc) if dnc is not None else False,
        })

    def _add_email(em: Any):
        s = str(em or "").strip().lower()
        if "@" in s and "." in s and s not in seen_e:
            seen_e.add(s)
            emails.append(s)

    def _walk(obj: Any, parent_key: str = ""):
        pkl = parent_key.lower()
        if isinstance(obj, list):
            for x in obj:
                _walk(x, parent_key=parent_key)
        elif isinstance(obj, str):
            if "email" in pkl:
                _add_email(obj)
            elif "mobile" in pkl or "cell" in pkl or "wireless" in pkl:
                _add_phone(obj, "Mobile")
            elif "landline" in pkl:
                _add_phone(obj, "Landline")
            elif "phone" in pkl and "type" not in pkl:
                _add_phone(obj, "Phone")
        elif isinstance(obj, dict):
            # Handle structured phone dicts
            if any(k in obj for k in ("phone", "phone_number", "number")) and any(k in obj for k in ("type", "line_type", "phone_type", "dnc")):
                _add_phone(
                    obj.get("phone") or obj.get("phone_number") or obj.get("number"),
                    obj.get("type") or obj.get("line_type") or obj.get("phone_type") or "Phone",
                    obj.get("dnc") or obj.get("do_not_call"),
                )
            for k, v in obj.items():
                kl = str(k).lower()
                if isinstance(v, (dict, list)):
                    _walk(v, parent_key=kl)
                elif isinstance(v, str):
                    _walk(v, parent_key=kl)

    _walk(payload)
    # Sort mobiles first
    phones.sort(key=lambda x: (0 if "mobile" in x["type"].lower() or "cell" in x["type"].lower() else 1))
    return {"phones": phones[:6], "emails": emails[:5]}


def _query_tracerfy_live(
    apn: str,
    county: str,
    state: str,
    address: str,
    city: str,
    zipcode: str,
) -> Optional[Dict[str, Any]]:
    """
    Call Tracerfy's sanctioned single-record REST API ($0.02-$0.04/hit; $0 on misses).
    Prefers Address Lookup when a real street number exists, else falls back to Parcel ID Lookup!
    """
    api_key = os.environ.get("TRACERFY_API_KEY", "").strip()
    if not api_key:
        return None

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    has_street_num = bool(re.match(r"^\d+\s+[A-Za-z]", str(address or "").strip()))
    attempts = []
    if has_street_num and city and state:
        attempts.append((
            "Tracerfy Address Lookup",
            TRACERFY_ADDRESS_URL,
            {"address": address.strip(), "city": city.strip(), "state": state.strip().upper(), "zip": str(zipcode or "").strip()[:5]},
        ))
    if apn and apn != "N/A" and county and state:
        attempts.append((
            "Tracerfy Parcel APN Lookup",
            TRACERFY_PARCEL_URL,
            {"parcel_id": apn.strip(), "county": county.strip(), "state": state.strip().upper()},
        ))

    for label, url, body in attempts:
        try:
            r = requests.post(url, headers=headers, json=body, timeout=15)
            if r.status_code != 200:
                continue
            data = r.json()
            extracted = _extract_phones_and_emails(data)
            if data.get("hit") or extracted["phones"] or extracted["emails"]:
                return {
                    "provider": label,
                    "hit": True,
                    "phones": extracted["phones"],
                    "emails": extracted["emails"],
                    "credits_used": data.get("credits_deducted", 1),
                    "raw_owner": data.get("owner_name") or data.get("name") or "",
                    "raw_mailing": data.get("mailing_address") or "",
                }
        except Exception:
            continue

    return {"provider": "Tracerfy API", "hit": False, "phones": [], "emails": [], "credits_used": 0}


def build_manual_lookup_links(owner_info: Dict[str, Any], city: str, state: str, address: str, mailing_address: str = "") -> Dict[str, str]:
    """Generate clean 1-click browser research links (zero automated scraping)."""
    st = (state or "").strip().upper()
    sos_url = STATE_SOS_URLS.get(st, f"https://www.google.com/search?q={urllib.parse.quote(st + ' secretary of state business search')}")
    name_q = owner_info.get("search_name") or owner_info.get("clean_name") or ""
    prop_loc_q = f"{city} {st}".strip()

    # For absentee owners, target people-search name lookups at their MAILING city/state (where phone/email is registered!)
    mail_clean = str(mailing_address or "").strip()
    mail_loc_q = ""
    if mail_clean and "Check County" not in mail_clean and "See " not in mail_clean and "," in mail_clean:
        m_parts = [p.strip() for p in mail_clean.split(",") if p.strip()]
        if len(m_parts) >= 2:
            tail = " ".join(m_parts[1:]).strip()
            m_csz = re.search(r"([A-Za-z][A-Za-z\s\.'-]{1,28}?)\s+([A-Z]{2})(?:\s+(\d{5}))?", tail)
            if m_csz:
                mail_loc_q = f"{m_csz.group(1).strip()} {m_csz.group(2).strip()}".strip()

    loc_q = mail_loc_q or prop_loc_q
    is_street_as_owner = bool(re.match(r"^\d+\s+[A-Za-z]", name_q))

    links: Dict[str, str] = {}
    if owner_info.get("is_entity") and not is_street_as_owner:
        if name_q:
            links["sos_registry"] = sos_url
            links["opencorporates"] = f"https://opencorporates.com/companies?q={urllib.parse.quote(name_q)}"
            links["google_entity"] = f"https://www.google.com/search?q={urllib.parse.quote(f'\"{name_q}\" {st} registered agent phone email')}"
    elif name_q and name_q != "Unknown Owner" and not is_street_as_owner:
        name_slug = re.sub(r"[^a-zA-Z0-9]+", "-", name_q).strip("-").lower()
        loc_slug = re.sub(r"[^a-zA-Z0-9]+", "-", loc_q).strip("-").lower()
        links["fastpeoplesearch"] = f"https://www.fastpeoplesearch.com/name/{name_slug}_{loc_slug}" if loc_slug else f"https://www.fastpeoplesearch.com/name/{name_slug}"
        links["truepeoplesearch"] = f"https://www.truepeoplesearch.com/results?name={urllib.parse.quote(name_q)}&citystatezip={urllib.parse.quote(loc_q)}"
        links["whitepages"] = f"https://www.whitepages.com/name/{name_slug}/{loc_slug}" if loc_slug else f"https://www.whitepages.com/name/{name_slug}"
        links["google_person"] = f"https://www.google.com/search?q={urllib.parse.quote(f'\"{name_q}\" {loc_q} phone')}"

    # Reverse-address lookup on Tax Mailing Address (crucial for MD iMAP & absentee owners!)
    if mail_clean and "Check County" not in mail_clean and re.match(r"^\d+\s+[A-Za-z]", mail_clean):
        parts = [p.strip() for p in mail_clean.split(",")]
        m_street = parts[0]
        m_csz = ", ".join(parts[1:]).strip()
        links["reverse_mailing_tps"] = (
            f"https://www.truepeoplesearch.com/resultaddress?streetaddress={urllib.parse.quote(m_street)}"
            f"&citystatezip={urllib.parse.quote(m_csz)}"
        )
        m_slug = re.sub(r"[^a-zA-Z0-9]+", "-", mail_clean).strip("-").lower()
        links["reverse_mailing_fps"] = f"https://www.fastpeoplesearch.com/address/{m_slug}"
        links["google_mailing"] = f"https://www.google.com/search?q={urllib.parse.quote(f'\"{mail_clean}\" owner phone')}"

    if address and address not in ("Vacant / Unaddressed", "0", "N/A"):
        links["google_address"] = f"https://www.google.com/search?q={urllib.parse.quote(f'{address} {prop_loc_q}')}"
    return links


def get_owner_contact_intel(
    owner_name: str,
    apn: str = "",
    county: str = "",
    state: str = "",
    address: str = "",
    city: str = "",
    zipcode: str = "",
    mailing_address: str = "",
    is_absentee: bool = False,
    offer_amount: float = 0.0,
    force_refresh: bool = False,
    allow_paid_api: bool = False,
) -> Dict[str, Any]:
    """
    Master Owner Contact & Skip-Trace Resolver.
    Always returns rich free owner/entity intel + 1-click links, AND auto-pulls live phones/emails
    when TRACERFY_API_KEY is configured AND allow_paid_api=True (fail-closed: restricted to authorized
    Telegram owner chat ID so public web visitors or strangers can never burn paid credits).
    """
    owner_info = classify_and_parse_owner(owner_name)
    cache_key = f"{state.upper()}|{county.lower()}|{re.sub(r'[^A-Z0-9]', '', str(apn or address).upper())}"
    cache = _load_cache()

    api_configured = bool(os.environ.get("TRACERFY_API_KEY", "").strip())
    paid_api_locked = bool(api_configured and not allow_paid_api)
    skip_res = None

    if allow_paid_api:
        if not force_refresh and cache_key in cache and cache[cache_key].get("hit"):
            skip_res = cache[cache_key]
            skip_res["cached"] = True
        elif api_configured and owner_info["entity_type"] != "Government / Tax-Forfeited":
            skip_res = _query_tracerfy_live(apn, county, state, address, city, zipcode)
            if skip_res and skip_res.get("hit"):
                skip_res["cached_at"] = int(time.time())
                cache[cache_key] = skip_res
                _save_cache()

    phones = (skip_res or {}).get("phones") or []
    emails = (skip_res or {}).get("emails") or []
    if paid_api_locked:
        provider = "Free County GIS (Paid Skip-Trace Locked to Owner Chat)"
    else:
        provider = (skip_res or {}).get("provider") or ("County GIS + Manual Lookup Links" if not api_configured else "Tracerfy API (No Match / $0 Billed)")

    links = build_manual_lookup_links(owner_info, city, state, address, mailing_address=mailing_address)

    # Ready-to-send Landsswap LLC outreach message (env-configurable sender name for public repo privacy)
    brand = os.environ.get("COMPANY_BRAND_NAME", "Landsswap LLC")
    sender = os.environ.get("CONTACT_SENDER_NAME", "acquisitions")
    intro = f"I'm reaching out from {brand}" if sender == "acquisitions" else f"my name is {sender} with {brand}"
    is_street_owner = bool(re.match(r"^\d+\s+[A-Za-z]", owner_info["clean_name"]))
    greet = (
        f"Hi {owner_info['first_name']}"
        if (owner_info["first_name"] and not is_street_owner)
        else ("Hello" if (is_street_owner or owner_info["clean_name"] == "Unknown Owner") else f"Hi {owner_info['clean_name']}")
    )
    prop_ref = address if (address and "Vacant" not in address) else f"your {county} County parcel ({apn})"
    offer_str = f" around ${offer_amount:,.0f}" if offer_amount > 0 else ""
    sms_template = (
        f"{greet}, {intro}. I saw you own {prop_ref} in {city or county}, {state}. "
        f"We buy land as-is for cash (no realtor fees, we cover all closing costs through title){offer_str}. "
        f"Would you consider an offer? Reply STOP to opt out."
    )

    return {
        "owner_raw": owner_info["raw"],
        "owner_clean": owner_info["clean_name"],
        "entity_type": owner_info["entity_type"],
        "is_entity": owner_info["is_entity"],
        "first_name": owner_info["first_name"],
        "last_name": owner_info["last_name"],
        "mailing_address": mailing_address or (skip_res or {}).get("raw_mailing") or "Check County Assessor / Tax Bill",
        "is_absentee": bool(is_absentee),
        "api_configured": api_configured,
        "paid_api_locked": paid_api_locked,
        "provider": provider,
        "cached": bool((skip_res or {}).get("cached", False)),
        "phones": phones,
        "emails": emails,
        "lookup_links": links,
        "sms_template": sms_template,
    }


def format_contact_section_telegram_html(contact: Dict[str, Any]) -> str:
    """Compact HTML block appended to /comp cards and standalone /contact responses."""
    esc = html.escape
    lines = [
        "📞 <b>OWNER &amp; LEAD CONTACT INTELLIGENCE (INTERNAL ONLY):</b>",
        f"• <b>Owner of Record:</b> <code>{esc(contact['owner_clean'])}</code> ({esc(contact['entity_type'])})",
        f"• <b>Tax Mailing Address:</b> <code>{esc(contact['mailing_address'])}</code>"
        + (" <i>(Absentee Owner 🎯)</i>" if contact.get("is_absentee") else ""),
    ]

    phones = contact.get("phones") or []
    emails = contact.get("emails") or []

    if phones:
        p_str = " | ".join(
            f"<code>{esc(p['number'])}</code> ({esc(p['type'])}{' ⚠️DNC' if p.get('dnc') else ''})"
            for p in phones[:4]
        )
        lines.append(f"• ☎️ <b>Phone(s):</b> {p_str}")
    if emails:
        e_str = ", ".join(f"<code>{esc(e)}</code>" for e in emails[:3])
        lines.append(f"• 📧 <b>Email(s):</b> {e_str}")

    if not phones and not emails:
        if contact.get("paid_api_locked"):
            lines.append("• 🔒 <b>Paid Skip-Trace:</b> <i>Restricted to authorized owner Telegram chat ($0 billed).</i>")
        elif contact.get("api_configured"):
            lines.append(f"• 🔍 <b>Skip-Trace ({esc(contact['provider'])}):</b> No phone/email match returned ($0 billed).")
        else:
            lines.append("• ⚡ <b>Auto Phone/Email Skip-Trace:</b> <i>Add <code>TRACERFY_API_KEY</code> in Render Env Vars ($0.02/hit, $0 misses, no monthly fee) for instant phones &amp; emails!</i>")

    # 1-click browser lookup buttons
    lk = contact.get("lookup_links") or {}
    link_parts = []
    if lk.get("sos_registry"):
        link_parts.append(f"<a href=\"{esc(lk['sos_registry'])}\">State SOS Registry</a>")
    if lk.get("opencorporates"):
        link_parts.append(f"<a href=\"{esc(lk['opencorporates'])}\">OpenCorporates</a>")
    if lk.get("google_entity"):
        link_parts.append(f"<a href=\"{esc(lk['google_entity'])}\">Search LLC Officer</a>")
    if lk.get("truepeoplesearch"):
        link_parts.append(f"<a href=\"{esc(lk['truepeoplesearch'])}\">TruePeopleSearch</a>")
    if lk.get("fastpeoplesearch"):
        link_parts.append(f"<a href=\"{esc(lk['fastpeoplesearch'])}\">FastPeopleSearch</a>")
    if lk.get("whitepages"):
        link_parts.append(f"<a href=\"{esc(lk['whitepages'])}\">Whitepages</a>")
    if lk.get("google_person"):
        link_parts.append(f"<a href=\"{esc(lk['google_person'])}\">Google Owner</a>")
    if lk.get("reverse_mailing_tps"):
        link_parts.append(f"<a href=\"{esc(lk['reverse_mailing_tps'])}\">Reverse Mail Addr (TPS)</a>")
    if lk.get("reverse_mailing_fps"):
        link_parts.append(f"<a href=\"{esc(lk['reverse_mailing_fps'])}\">Reverse Mail Addr (FPS)</a>")
    if lk.get("google_mailing") and not lk.get("google_person"):
        link_parts.append(f"<a href=\"{esc(lk['google_mailing'])}\">Google Mail Addr</a>")
    if link_parts:
        lines.append("• 🔎 <b>1-Click Owner Lookup:</b> " + " | ".join(link_parts[:4]))

    return "\n".join(lines)


def format_standalone_contact_telegram_html(subj: Dict[str, Any], contact: Dict[str, Any], offer_amt: float = 0.0) -> str:
    """Rich standalone Telegram card for /contact <Address or APN>."""
    esc = html.escape
    lines = [
        f"📇 <b>OWNER LEAD &amp; SKIP-TRACE CARD — {esc(subj['county'].upper())}, {esc(subj['state'])}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>Property:</b> <code>{esc(subj['full_location'])}</code>",
        f"🏷️ <b>APN:</b> <code>{esc(subj['apn'])}</code> | <b>Size:</b> {subj['acres']:.3f} ac | <b>County Val:</b> <b>${subj['county_val']:,.0f}</b>",
        "",
        format_contact_section_telegram_html(contact),
        "",
        "💬 <b>READY-TO-SEND OUTREACH TEXT (COPY &amp; SEND):</b>",
        f"<code>{esc(contact['sms_template'])}</code>",
        "",
        "<i>⚠️ TCPA Reminder: Always scrub numbers against the National DNC Registry &amp; honor opt-outs before texting/calling.</i>",
    ]
    return "\n".join(lines)
