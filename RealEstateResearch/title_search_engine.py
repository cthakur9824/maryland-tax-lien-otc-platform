"""
Maryland Title Search & Confluence Intelligence Engine
Performs deep deed chain analysis, prior liber/folio tracing, plat book validation,
Title Confluence Scoring (0-100 / Grade A-F), and generates direct verification links
for MDLandRec.net and Maryland Judiciary Case Search.
"""

import urllib.parse
import re
from typing import Dict, Any, List, Tuple

# Maryland County Code mapping for MDLandRec and Court records
COUNTY_CODE_MAP = {
    "ALLE": {"code": "01", "name": "Allegany County", "circuit": "Allegany County Circuit Court"},
    "ANNE": {"code": "02", "name": "Anne Arundel County", "circuit": "Anne Arundel County Circuit Court"},
    "BALT_CITY": {"code": "03", "name": "Baltimore City", "circuit": "Baltimore City Circuit Court"},
    "BALT_CO": {"code": "04", "name": "Baltimore County", "circuit": "Baltimore County Circuit Court"},
    "CALV": {"code": "05", "name": "Calvert County", "circuit": "Calvert County Circuit Court"},
    "CARO": {"code": "06", "name": "Caroline County", "circuit": "Caroline County Circuit Court"},
    "CARR": {"code": "07", "name": "Carroll County", "circuit": "Carroll County Circuit Court"},
    "CECI": {"code": "08", "name": "Cecil County", "circuit": "Cecil County Circuit Court"},
    "CHAR": {"code": "09", "name": "Charles County", "circuit": "Charles County Circuit Court"},
    "DORC": {"code": "10", "name": "Dorchester County", "circuit": "Dorchester County Circuit Court"},
    "FRED": {"code": "11", "name": "Frederick County", "circuit": "Frederick County Circuit Court"},
    "GARR": {"code": "12", "name": "Garrett County", "circuit": "Garrett County Circuit Court"},
    "HARF": {"code": "13", "name": "Harford County", "circuit": "Harford County Circuit Court"},
    "HOWA": {"code": "14", "name": "Howard County", "circuit": "Howard County Circuit Court"},
    "KENT": {"code": "15", "name": "Kent County", "circuit": "Kent County Circuit Court"},
    "MONT": {"code": "16", "name": "Montgomery County", "circuit": "Montgomery County Circuit Court"},
    "PRIN": {"code": "17", "name": "Prince George's County", "circuit": "Prince George's County Circuit Court"},
    "QUEE": {"code": "18", "name": "Queen Anne's County", "circuit": "Queen Anne's County Circuit Court"},
    "STMA": {"code": "19", "name": "St. Mary's County", "circuit": "St. Mary's County Circuit Court"},
    "SOME": {"code": "20", "name": "Somerset County", "circuit": "Somerset County Circuit Court"},
    "TALB": {"code": "21", "name": "Talbot County", "circuit": "Talbot County Circuit Court"},
    "WASH": {"code": "22", "name": "Washington County", "circuit": "Washington County Circuit Court"},
    "WICO": {"code": "23", "name": "Wicomico County", "circuit": "Wicomico County Circuit Court"},
    "WORC": {"code": "24", "name": "Worcester County", "circuit": "Worcester County Circuit Court"}
}

def clean_val(val: Any) -> str:
    if val is None or val == "" or str(val).lower() in ["none", "null", "nan"]:
        return "N/A"
    return str(val).strip()

def analyze_maryland_title(prop: Dict[str, Any], tax_info: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Analyzes property deed chain, legal description, ownership structure,
    and calculates a Title Confluence & Risk Score.
    """
    tax_info = tax_info or {}
    jurs = prop.get("jurisdiction", "ANNE").upper()
    county_meta = COUNTY_CODE_MAP.get(jurs, {"code": "02", "name": "Anne Arundel County", "circuit": "Circuit Court"})
    
    trans = prop.get("transfer_history", {})
    legal = prop.get("legal", {})
    owner_mail = prop.get("owner_mailing", {})
    val = prop.get("valuation", {})
    
    # Deed and chain data
    curr_liber = clean_val(trans.get("deed_liber"))
    curr_folio = clean_val(trans.get("deed_folio"))
    prior_liber = clean_val(trans.get("prior_liber"))
    prior_folio = clean_val(trans.get("prior_folio"))
    trans_date = clean_val(trans.get("transfer_date"))
    
    raw_price = trans.get("consideration_price")
    try:
        price_num = float(raw_price) if raw_price is not None and str(raw_price).strip() != "" else None
    except (ValueError, TypeError):
        price_num = None
        
    tot_val = val.get("total_value")
    try:
        tot_val_num = float(tot_val) if tot_val is not None else 0.0
    except (ValueError, TypeError):
        tot_val_num = 0.0

    # Plat and subdivision data
    subdiv = clean_val(legal.get("subdivision"))
    lot = clean_val(legal.get("lot"))
    sec = clean_val(legal.get("section"))
    blk = clean_val(legal.get("block"))
    map_no = clean_val(legal.get("map"))
    grid_no = clean_val(legal.get("grid"))
    parcel_no = clean_val(legal.get("parcel"))
    legal_desc = f"{clean_val(legal.get('legal1'))} {clean_val(legal.get('legal2'))} {clean_val(legal.get('legal3'))}".replace("N/A", "").strip()
    
    # Ownership & Absentee
    owner_name = tax_info.get("owner_of_record") or clean_val(owner_mail.get("line1"))
    if owner_name == "N/A" and prop.get("owner"):
        owner_name = prop.get("owner")
    is_absentee = owner_mail.get("is_absentee", False)
    owner_state = clean_val(owner_mail.get("state")).upper()
    is_out_of_state = (owner_state != "MD" and owner_state != "N/A")
    
    # Tax delinquency flag
    tax_sale_flag = tax_info.get("tax_sale_flag", False)
    
    # Detect Ownership Entity Type
    entity_type = "Individual / Private Party"
    owner_upper = owner_name.upper()
    if any(k in owner_upper for k in ["LLC", "INC", "CORP", "L.L.C.", "COMPANY", "LTD", "LP", "GROUP", "PARTNERS", "HOLDINGS", "DEVELOPMENT"]):
        entity_type = "Corporate Entity (LLC / Corp)"
    elif any(k in owner_upper for k in ["TRUST", "TRUSTEE", "ESTATE", "HEIRS", "ET AL", "SUCCESSOR", "DECEASED"]):
        entity_type = "Trust / Estate / Joint Heirs"
    elif any(k in owner_upper for k in ["CHURCH", "COUNTY", "MARYLAND", "COMMISSIONERS", "MAYOR", "HOUSING AUTHORITY", "BOARD OF EDUCATION"]):
        entity_type = "Public / Institutional / Exempt"

    # ==================== TITLE CONFLUENCE SCORING ====================
    score = 100
    risk_factors = []
    positive_factors = []
    
    # 1. Chain of Title Integrity
    has_curr_deed = (curr_liber != "N/A" and curr_folio != "N/A")
    has_prior_deed = (prior_liber != "N/A" and prior_folio != "N/A")
    
    if has_curr_deed:
        positive_factors.append(f"Recorded current deed verified (Liber {curr_liber} / Folio {curr_folio}).")
    else:
        score -= 25
        risk_factors.append("Missing or unindexed current deed Liber/Folio in county cadastre.")
        
    if has_prior_deed:
        positive_factors.append(f"Prior chain of title link verified (Prior Liber {prior_liber} / Folio {prior_folio}).")
    else:
        score -= 10
        risk_factors.append("Prior deed reference unindexed; full 30-year manual grantor search required on MDLandRec.")

    # 2. Consideration & Transfer Type
    if price_num is not None:
        if price_num == 0:
            score -= 15
            risk_factors.append("$0 Nominal Consideration: Deed of Gift, Family Transfer, or Estate Distribution (Heirship / Medicaid lien audit required).")
        elif price_num < 1000 and tot_val_num > 20000:
            score -= 10
            risk_factors.append(f"Sub-market consideration (${price_num:,.0f} vs ${tot_val_num:,.0f} assessment) indicates non-arms-length transaction.")
        else:
            positive_factors.append(f"Arms-length consideration recorded (${price_num:,.0f}).")
    else:
        score -= 5
        risk_factors.append("Consideration price unrecorded or missing from digital roll.")

    # 3. Platted Subdivision vs Raw Metes & Bounds
    is_platted = (subdiv != "N/A" or lot != "N/A" or blk != "N/A")
    if is_platted:
        positive_factors.append(f"Formal subdivision parcel (Subdivision: {subdiv}, Lot {lot}). Clean boundary definition.")
    else:
        score -= 12
        risk_factors.append("Unplatted metes-and-bounds or acreage tract; boundary survey & access easement verification required.")

    # 4. Absentee & Entity Complexity
    if entity_type == "Trust / Estate / Joint Heirs":
        score -= 15
        risk_factors.append("Estate/Heirship/Trust ownership: Requires Letters of Administration, Death Certificates, or Court Probate approval.")
    elif is_out_of_state:
        score -= 8
        risk_factors.append(f"Out-of-state absentee owner ({owner_state}): Higher risk of missing notice, delinquent sub-liens, or unprobated heirs.")
    elif is_absentee:
        score -= 3
        risk_factors.append("Non-owner occupied property (investor/rental holding).")

    # 5. Tax & Municipal Super-Priority Lien Risk
    if tax_sale_flag:
        score -= 25
        risk_factors.append("ACTIVE TAX DELINQUENCY / TAX SALE: Super-priority municipal tax lien attached to property.")
    else:
        positive_factors.append("No active tax sale certificate flags identified in county records.")

    # Clamp score between 0 and 100
    score = max(0, min(100, score))
    
    # Assign Grade
    if score >= 90:
        grade = "A"
        grade_desc = "Excellent / Clean Title Profile"
        badge = "🟢"
    elif score >= 75:
        grade = "B"
        grade_desc = "Good / Low-Risk Standard Title"
        badge = "🟢"
    elif score >= 60:
        grade = "C"
        grade_desc = "Moderate Risk / Title Curative Items Required"
        badge = "🟡"
    elif score >= 40:
        grade = "D"
        grade_desc = "High Risk / Clouded Title or Missing Probate"
        badge = "🟠"
    else:
        grade = "F"
        grade_desc = "Severe Defect Risk / Active Tax Sale or Broken Chain"
        badge = "🔴"

    # ==================== GENERATE VERIFICATION URLS ====================
    from sdat_engine import build_maryland_public_urls
    pub_urls = build_maryland_public_urls(
        acct_id=prop.get("account_id") or "",
        raw_sdat_url=prop.get("sdat_web_url") or "",
    )

    # 1. MDLandRec.net Reference (Maryland State Archives requires free login for deed images)
    mdlandrec_url = pub_urls["mdlandrec_url"]
    mdlandrec_query_note = f"County: {county_meta['name']} (Code {county_meta['code']}) | Book: {curr_liber} | Page: {curr_folio}"
    
    # 2. Maryland Judiciary Case Search URL
    # Query owner name in MD Judiciary Case Search
    encoded_owner = urllib.parse.quote(owner_name)
    judiciary_search_url = f"https://casesearch.courts.state.md.us/casesearch/processDisclaimer.jis"
    
    # 3. Public non-admin SDAT / iMAP & Plats URLs
    sdat_url = pub_urls["sdat_web_url"]
    sdat_search_url = pub_urls["sdat_search_url"]
    plats_url = pub_urls["plats_url"]

    # Required Contract Title Contingencies
    recommended_contingencies = [
        "Title Commitment with Standard ALTA Owner's Policy ($0 exceptions on prior mortgages/liens).",
        "Marketable fee-simple title conveyed via General Warranty Deed (or Special Warranty Deed for Corporate/REO).",
        "Clearance of all real estate taxes, water/sewer charges, and municipal benefit assessments through closing date."
    ]
    if price_num == 0 or "Estate" in entity_type:
        recommended_contingencies.append("Affidavit of Heirship & certified copy of probate court discharge / estate letters.")
    if not is_platted:
        recommended_contingencies.append("Boundary survey contingency verifying non-encroached access to public right-of-way.")

    return {
        "score": score,
        "grade": grade,
        "grade_desc": grade_desc,
        "badge": badge,
        "entity_type": entity_type,
        "owner_of_record": owner_name,
        "current_deed": {
            "liber": curr_liber,
            "folio": curr_folio,
            "transfer_date": trans_date,
            "consideration": price_num,
            "consideration_str": f"${price_num:,.0f}" if price_num is not None else "N/A"
        },
        "prior_deed": {
            "liber": prior_liber,
            "folio": prior_folio
        },
        "plat": {
            "subdivision": subdiv,
            "lot": lot,
            "section": sec,
            "block": blk,
            "map": map_no,
            "grid": grid_no,
            "parcel": parcel_no,
            "legal_description": legal_desc
        },
        "positive_factors": positive_factors,
        "risk_factors": risk_factors,
        "recommended_contingencies": recommended_contingencies,
        "county_meta": county_meta,
        "links": {
            "dossier_url": pub_urls["dossier_url"],
            "mdlandrec_url": mdlandrec_url,
            "mdlandrec_note": mdlandrec_query_note,
            "judiciary_url": judiciary_search_url,
            "sdat_url": sdat_url,
            "sdat_search_url": sdat_search_url,
            "plats_url": plats_url,
        }
    }

def format_title_telegram_card(prop: Dict[str, Any], title_res: Dict[str, Any]) -> str:
    """
    Formats an investor-friendly Title Search & Confluence Card for Telegram.
    """
    addr = prop.get("address", "Unknown Address")
    city = prop.get("city", "")
    acct = prop.get("account_id", "N/A")
    c_meta = title_res["county_meta"]
    
    score = title_res["score"]
    grade = title_res["grade"]
    desc = title_res["grade_desc"]
    badge = title_res["badge"]
    
    curr = title_res["current_deed"]
    prior = title_res["prior_deed"]
    plat = title_res["plat"]
    
    msg = f"📜 *MARYLAND TITLE SEARCH & CONFLUENCE REPORT*\n━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"📍 *Property:* `{addr}, {city} MD`\n"
    msg += f"🏛 *Jurisdiction:* {c_meta['name']} (Code `{c_meta['code']}`)\n"
    msg += f"🏷 *SDAT Account ID:* `{acct}`\n"
    msg += f"👤 *Owner of Record:* `{title_res['owner_of_record']}`\n"
    msg += f"🏢 *Entity Structure:* {title_res['entity_type']}\n\n"
    
    msg += f"🎯 *TITLE CONFLUENCE SCORE: {badge} {score}/100 (Grade {grade})*\n"
    msg += f"Status: *{desc}*\n\n"
    
    msg += f"📑 *Recorded Deed & Chain of Title:*\n"
    msg += f"• *Current Deed:* Liber `{curr['liber']}` / Folio `{curr['folio']}`\n"
    msg += f"• *Recorded Date:* `{curr['transfer_date']}`\n"
    msg += f"• *Recorded Consideration:* `{curr['consideration_str']}`\n"
    if prior['liber'] != 'N/A' and prior['folio'] != 'N/A':
        msg += f"• *Prior Chain Link:* Liber `{prior['liber']}` / Folio `{prior['folio']}`\n"
    else:
        msg += f"• *Prior Chain Link:* `Unindexed in cadastre (Manual search on MDLandRec)`\n"
        
    msg += f"\n🗺 *Plat & Legal Identification:*\n"
    if plat['subdivision'] != 'N/A':
        msg += f"• *Subdivision:* `{plat['subdivision']}`\n"
    if plat['lot'] != 'N/A':
        msg += f"• *Lot / Block / Sec:* Lot `{plat['lot']}`, Blk `{plat['block']}`, Sec `{plat['section']}`\n"
    msg += f"• *Tax Map/Grid/Parcel:* Map `{plat['map']}`, Grid `{plat['grid']}`, Parcel `{plat['parcel']}`\n"
    if plat['legal_description']:
        msg += f"• *Legal:* `{plat['legal_description'][:80]}`\n"

    msg += f"\n🔍 *Title Confluence Audit:*\n"
    for p in title_res["positive_factors"]:
        msg += f"  ✅ {p}\n"
    for r in title_res["risk_factors"]:
        msg += f"  ⚠️ *Risk:* {r}\n"
        
    msg += f"\n🛡 *Required Closing Contingencies:*\n"
    for c in title_res["recommended_contingencies"][:3]:
        msg += f"  • {c}\n"

    msg += f"\n🔗 *Direct Verification Portals:*\n"
    msg += f"• [Live Parcel & Title Dossier (No Login)]({title_res['links']['dossier_url']})\n"
    msg += f"• [MD Parcel Record (No Login)]({title_res['links']['sdat_url']})\n"
    msg += f"• [SDAT Public Search Portal]({title_res['links'].get('sdat_search_url', 'https://sdat.dat.maryland.gov/RealProperty/Pages/default.aspx')})\n"
    msg += f"• [MD Survey Plats (No Login)]({title_res['links'].get('plats_url', 'https://plats.msa.maryland.gov/')})\n"
    msg += f"• [Maryland Judiciary Case Search]({title_res['links']['judiciary_url']})\n"
    msg += f"• [MDLandRec Deeds (Free Login Req.)]({title_res['links']['mdlandrec_url']}) (`{title_res['links']['mdlandrec_note']}`)"
    
    return msg

def format_title_wiki_section(title_res: Dict[str, Any]) -> str:
    """
    Formats markdown section for Obsidian Wiki export.
    """
    curr = title_res["current_deed"]
    prior = title_res["prior_deed"]
    plat = title_res["plat"]
    c_meta = title_res["county_meta"]
    
    md = f"## 📜 Title Search & Chain of Title Dossier\n\n"
    md += f"* **Title Confluence Score**: **{title_res['badge']} {title_res['score']}/100 (Grade {title_res['grade']} - {title_res['grade_desc']})**\n"
    md += f"* **Owner of Record**: **{title_res['owner_of_record']}** ({title_res['entity_type']})\n"
    md += f"* **Recording Jurisdiction**: {c_meta['name']} (Circuit Court / MDLandRec Code: `{c_meta['code']}`)\n\n"
    
    md += f"| Instrument Level | Liber (Book) | Folio (Page) | Transfer Date | Consideration | Conveyance / Notes |\n"
    md += f"| :--- | :---: | :---: | :---: | :---: | :--- |\n"
    md += f"| **Current Recorded Deed** | `{curr['liber']}` | `{curr['folio']}` | `{curr['transfer_date']}` | `{curr['consideration_str']}` | Primary Recorded Title Instrument |\n"
    md += f"| **Prior Chain Link** | `{prior['liber']}` | `{prior['folio']}` | Historic | N/A | Prior Link in Grantor/Grantee Chain |\n\n"
    
    md += f"### 🔍 Title Audit & Confluence Findings\n"
    for p in title_res["positive_factors"]:
        md += f"* ✅ **Positive**: {p}\n"
    for r in title_res["risk_factors"]:
        md += f"* ⚠️ **Risk / Exception**: {r}\n"
        
    md += f"\n### 🛡️ Recommended Purchase & Closing Contingencies\n"
    for c in title_res["recommended_contingencies"]:
        md += f"1. {c}\n"
        
    md += f"\n### 🔗 Primary Title Verification Links\n"
    md += f"* **MDLandRec.net**: [{title_res['links']['mdlandrec_note']}]({title_res['links']['mdlandrec_url']})\n"
    md += f"* **Maryland Judiciary Case Search**: [Search Case Dockets for {title_res['owner_of_record']}]({title_res['links']['judiciary_url']})\n"
    md += f"* **SDAT Real Property Data**: [View State Assessment Record]({title_res['links']['sdat_url']})\n"
    
    return md


# ==============================================================================
# NATIONWIDE (50-STATE + DC) DEED PROTECTION HIERARCHY, PRE-PURCHASE 5-POINT
# LOT CHECKLIST & TIER-1 PRELIMINARY TITLE SCREEN (FREE PUBLIC-RECORD ENGINE)
# ==============================================================================

import html as _html
from typing import Optional

DEED_TYPES_HIERARCHY: List[Dict[str, Any]] = [
    {
        "rank": 1,
        "key": "general_warranty",
        "name": "General Warranty Deed",
        "short": "General Warranty",
        "badge": "🟢",
        "risk_level": "LOW",
        "protection_tagline": "Best protection (HIGHEST PROTECTION)",
        "seller_promise": "Seller gives broad title warranties covering entire history of title.",
        "old_title_protection": "YES",
        "good_for_lot": "YES — BEST CHOICE",
        "decision_rule": "SELECT THIS — Strongest protection when paired with Owner's Title Insurance.",
        "typical_channel": "Standard MLS & direct-to-seller off-market PSA closings through title company.",
        "discount_target": "Standard underwriting (50–75% of ARV/ERV depending on spread).",
        "score_delta": 5,
        "keywords": ["general warranty", "full warranty", "statutory warranty", "warranty deed", "gwd"],
    },
    {
        "rank": 2,
        "key": "special_warranty",
        "name": "Special / Limited Warranty Deed",
        "short": "Special / Limited Warranty",
        "badge": "🔵",
        "risk_level": "MEDIUM",
        "protection_tagline": "Good if insured",
        "seller_promise": "Seller covers only title problems created during seller's ownership period.",
        "old_title_protection": "NO — not older issues",
        "good_for_lot": "YES — if title insurance and title search are clean",
        "decision_rule": "ACCEPTABLE — Good option with clean title search + Owner's Title Insurance.",
        "typical_channel": "Corporate/LLC resales, builder lots, bank REO, AR COSL limited warranty deeds.",
        "discount_target": "Standard underwriting once clean title commitment & policy are confirmed.",
        "score_delta": -3,
        "keywords": ["special warranty", "limited warranty", "covenant deed", "grant deed", "swd", "lwd"],
    },
    {
        "rank": 3,
        "key": "bargain_sale",
        "name": "Bargain & Sale Deed",
        "short": "Bargain & Sale",
        "badge": "🟡",
        "risk_level": "MEDIUM-HIGH",
        "protection_tagline": "Limited protection",
        "seller_promise": "Seller transfers ownership (implies right to convey) with little or no warranty.",
        "old_title_protection": "USUALLY NO",
        "good_for_lot": "MAYBE — only with deep due diligence",
        "decision_rule": "BUY ONLY if heavily discounted and reviewed by a title company or attorney.",
        "typical_channel": "Municipal surplus sales, estate distributions, foreclosure resales, investor flips.",
        "discount_target": "Deep discount + budget O&E search ($75–$175) or full title exam.",
        "score_delta": -10,
        "keywords": ["bargain & sale", "bargain and sale", "bargain sale", "bsd", "executor", "fiduciary", "administrator", "personal representative"],
    },
    {
        "rank": 4,
        "key": "quitclaim",
        "name": "Quitclaim Deed",
        "short": "Quitclaim",
        "badge": "🟠",
        "risk_level": "HIGH",
        "protection_tagline": "Very little protection",
        "seller_promise": "Seller transfers only whatever interest they may have — zero title warranty.",
        "old_title_protection": "NO",
        "good_for_lot": "USUALLY AVOID",
        "decision_rule": "USUALLY AVOID unless family transfer, title cleanup, or deep discount where you fully understand the risk.",
        "typical_channel": "Private Bid4Assets / eBay resales, inter-family transfers, LLC vesting changes, title curative.",
        "discount_target": "Target Day-1 All-In (incl. BP + doc fees!) <= 25% of verified EMV; exit via Cash QC / CFD.",
        "score_delta": -18,
        "keywords": ["quitclaim", "quit claim", "quit-claim", "qcd", "release deed"],
    },
    {
        "rank": 5,
        "key": "tax_foreclosure",
        "name": "Tax / Trustee / Foreclosure Deed",
        "short": "Tax / Trustee / Foreclosure",
        "badge": "🔴",
        "risk_level": "HIGH",
        "protection_tagline": "High title risk (LOWEST PROTECTION)",
        "seller_promise": "Conveys interest obtained through legal process, often with little or no warranty.",
        "old_title_protection": "NO",
        "good_for_lot": "ONLY at a discount and after title review",
        "decision_rule": "BUY ONLY if heavily discounted and reviewed by a title company or attorney. Plan Quiet Title / TTS for retail resale.",
        "typical_channel": "County tax-deed auctions, Sheriff / Monition sales, Treasurer's / Commissioner's deeds, Trustee sales.",
        "discount_target": "Deep wholesale discount factoring Quiet Title ($2.5k–$4.5k) or TTS — or CFD exit on sub-$5k lots.",
        "score_delta": -20,
        "keywords": [
            "tax deed", "treasurer", "sheriff", "trustee", "foreclosure", "commissioner",
            "monition", "forfeited", "state patent", "collector's deed", "auction deed",
            "master's deed", "clerk's deed", "tax title", "deed in lieu", "cosl",
        ],
    },
]

DEED_BY_KEY: Dict[str, Dict[str, Any]] = {d["key"]: d for d in DEED_TYPES_HIERARCHY}

BEST_PRACTICAL_DEED_RULE = (
    "General Warranty Deed first. Special / Limited Warranty Deed second. "
    "Be very cautious with Bargain & Sale, Tax, Trustee, or Quitclaim deeds."
)
TITLE_INSURANCE_FOOTNOTE = "Title insurance and clean title matter more than the deed name alone."

# Curated official state land-record / recorder / court directories (no login bypass; official public links)
STATE_LAND_RECORDS_PORTALS: Dict[str, Dict[str, str]] = {
    "MD": {"label": "MDLandRec.net (Free Login)", "url": "https://mdlandrec.net/main/", "courts_label": "MD Judiciary Case Search", "courts_url": "https://casesearch.courts.state.md.us/casesearch/processDisclaimer.jis"},
    "CT": {"label": "CT Town Clerks Land Records", "url": "https://connecticut-townclerks.org/", "courts_label": "CT Judicial Civil Inquiry", "courts_url": "https://civilinquiry.jud.ct.gov/"},
    "NJ": {"label": "NJ County Clerks Directory", "url": "https://njcountyrecording.com/", "courts_label": "NJ Courts Public Access", "courts_url": "https://www.njcourts.gov/public/find-a-case"},
    "AR": {"label": "AR COSL Tax-Delinquent Deeds", "url": "https://www.cosl.org/", "courts_label": "AR CourtConnect", "courts_url": "https://caseinfo.arcourts.gov/"},
    "MN": {"label": "MN County Recorders Directory", "url": "https://www.mncounty.org/", "courts_label": "MN Court Records Online", "courts_url": "https://publicaccess.courts.state.mn.us/"},
    "NC": {"label": "NC Assn. of Registers of Deeds", "url": "https://www.ncard.us/", "courts_label": "NC eCourts Portal", "courts_url": "https://portal-nc.tylertech.cloud/Portal/"},
    "WI": {"label": "WI Register of Deeds Assn.", "url": "https://www.wrdaonline.org/", "courts_label": "WI Circuit Court Access (WCCA)", "courts_url": "https://wcca.wicourts.gov/"},
    "VA": {"label": "VA Circuit Court Land Records", "url": "https://www.vacourts.gov/courts/circuit/land_records.html", "courts_label": "VA Court Case Information", "courts_url": "https://eapps.courts.state.va.us/ocis/"},
    "DE": {"label": "DE Recorder of Deeds Info", "url": "https://de.gov/", "courts_label": "DE CourtConnect", "courts_url": "https://courtconnect.courts.delaware.gov/"},
    "WV": {"label": "WV County Clerks Directory", "url": "https://sos.wv.gov/elections/Pages/CountyClerkDirectory.aspx", "courts_label": "WV Judiciary", "courts_url": "https://www.courtswv.gov/"},
    "IN": {"label": "IN Recorders Assn. (Doxpop)", "url": "https://www.indianarecorders.org/", "courts_label": "IN MyCase Court Search", "courts_url": "https://public.courts.in.gov/mycase/"},
    "IL": {"label": "IL County Recorders (Judici/Laredo)", "url": "https://www.judici.com/", "courts_label": "IL Judici Court Search", "courts_url": "https://www.judici.com/"},
    "CO": {"label": "CO County Clerks Assn.", "url": "https://www.coclerks.org/", "courts_label": "CO Judicial Branch", "courts_url": "https://www.courts.state.co.us/"},
    "FL": {"label": "MyFloridaCounty Official Records", "url": "https://www.myfloridacounty.com/official_records/", "courts_label": "FL Clerks & Courts", "courts_url": "https://www.flclerks.com/"},
    "TX": {"label": "TexasFile County Clerk Records", "url": "https://www.texasfile.com/", "courts_label": "TX Judicial Online (re:SearchTX)", "courts_url": "https://research.txcourts.gov/"},
    "GA": {"label": "GSCCCA GA Deeds & Liens", "url": "https://www.gsccca.org/", "courts_label": "GA Courts Portal", "courts_url": "https://georgiacourts.gov/"},
    "PA": {"label": "PA Recorder of Deeds Info", "url": "https://www.parecorders.org/", "courts_label": "PA Unified Judicial System", "courts_url": "https://ujsportal.pacourts.us/CaseSearch"},
    "OH": {"label": "OH Recorders Assn.", "url": "https://www.ohiorecorders.com/", "courts_label": "OH Supreme Court Links", "courts_url": "https://www.supremecourt.ohio.gov/"},
    "SC": {"label": "SC Counties Register of Deeds", "url": "https://www.sccounties.org/", "courts_label": "SC Public Index", "courts_url": "https://www.sccourts.org/caseSearch/"},
    "TN": {"label": "TN Register of Deeds (TitleSearcher)", "url": "https://www.tn.gov/", "courts_label": "TN Administrative Office of Courts", "courts_url": "https://www.tncourts.gov/"},
    "MS": {"label": "MS Chancery Clerks (Deed Records)", "url": "https://www.sos.ms.gov/", "courts_label": "MS Electronic Courts (MEC)", "courts_url": "https://courts.ms.gov/"},
    "CA": {"label": "CA County Recorders Directory", "url": "https://www.cdph.ca.gov/", "courts_label": "CA Courts Case Access", "courts_url": "https://www.courts.ca.gov/"},
    "NY": {"label": "NYC ACRIS / NY County Clerks", "url": "https://a836-acris.nyc.gov/CP/", "courts_label": "NY Unified Court System", "courts_url": "https://iapps.courts.state.ny.us/"},
}


def _safe_float_ts(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        s = str(val).replace("$", "").replace(",", "").strip()
        return float(s) if s else default
    except (TypeError, ValueError):
        return default


def extract_deed_hint_from_query(raw_query: str) -> Tuple[str, str]:
    """
    Parse an optional `deed:<type>` modifier out of a user query, e.g.:
      '930-22597-000 deed:quitclaim' -> ('930-22597-000', 'quitclaim')
      'deed=warranty 145 Forest Rd, Glen Burnie' -> ('145 Forest Rd, Glen Burnie', 'warranty')
    """
    q = str(raw_query or "").strip()
    m = re.search(r"\bdeed\s*[:=]\s*([a-zA-Z0-9_/&-]+)", q, flags=re.I)
    if not m:
        return q, ""
    hint = m.group(1).strip().replace("_", " ").replace("-", " ")
    cleaned = (q[:m.start()] + " " + q[m.end():]).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned, hint


def classify_deed_type(
    raw_text: str = "",
    state_code: str = "",
    is_tax_sale: bool = False,
) -> Dict[str, Any]:
    """
    Classify a deed string into the 5-tier Deed Protection Hierarchy.
    Checks most-specific strings first (e.g. 'special warranty' before 'warranty').
    """
    txt = str(raw_text or "").strip().lower()
    st = str(state_code or "").upper().strip()

    # Short single-token aliases for /deed <arg> or deed:<arg>
    alias_map = {
        "1": "general_warranty",
        "gw": "general_warranty",
        "gwd": "general_warranty",
        "wd": "general_warranty",
        "general": "general_warranty",
        "warranty": "general_warranty",
        "2": "special_warranty",
        "sw": "special_warranty",
        "swd": "special_warranty",
        "lw": "special_warranty",
        "lwd": "special_warranty",
        "special": "special_warranty",
        "limited": "special_warranty",
        "grant": "special_warranty",
        "3": "bargain_sale",
        "bs": "bargain_sale",
        "bsd": "bargain_sale",
        "bargain": "bargain_sale",
        "4": "quitclaim",
        "qc": "quitclaim",
        "qcd": "quitclaim",
        "quit": "quitclaim",
        "5": "tax_foreclosure",
        "tax": "tax_foreclosure",
        "trustee": "tax_foreclosure",
        "sheriff": "tax_foreclosure",
        "foreclosure": "tax_foreclosure",
        "auction": "tax_foreclosure",
        "treasurer": "tax_foreclosure",
    }

    matched_key = None
    if txt in alias_map:
        matched_key = alias_map[txt]
    elif txt:
        # Order matters: check special/limited BEFORE general warranty, tax/quitclaim BEFORE warranty
        check_order = ["special_warranty", "tax_foreclosure", "quitclaim", "bargain_sale", "general_warranty"]
        for key in check_order:
            meta = DEED_BY_KEY[key]
            if any(kw in txt for kw in meta["keywords"]):
                matched_key = key
                break

    if matched_key:
        info = dict(DEED_BY_KEY[matched_key])
        info["confirmed"] = True
        info["source_text"] = str(raw_text).strip()
        return info

    # Fallback when deed instrument is not provided by free public GIS
    if is_tax_sale:
        info = dict(DEED_BY_KEY["tax_foreclosure"])
        info["confirmed"] = False
        info["source_text"] = f"Inferred from active tax sale / auction context ({st or 'US'}) — confirm exact instrument"
        return info

    return {
        "rank": 0,
        "key": "unconfirmed",
        "name": "Unconfirmed Deed Instrument",
        "short": "Unconfirmed — Verify!",
        "badge": "❓",
        "risk_level": "VERIFY",
        "protection_tagline": "Free GIS does not show warranty clauses",
        "seller_promise": "Confirm actual deed type in Purchase Agreement or Auction Terms before signing/bidding.",
        "old_title_protection": "VERIFY",
        "good_for_lot": "Request General Warranty (or Special Warranty + Title Ins.)",
        "decision_rule": "Ask seller/title co. for General Warranty Deed + Owner's Title Insurance first.",
        "typical_channel": "Standard check — pass `deed:quitclaim`, `deed:tax`, `deed:special`, or `deed:warranty` to simulate.",
        "discount_target": "Price per confirmed deed risk tier.",
        "score_delta": -5,
        "confirmed": False,
        "source_text": "",
    }


def _detect_owner_entity_type(owner_name: str) -> str:
    up = str(owner_name or "").upper()
    if not up or up in ("N/A", "NONE", "UNKNOWN") or up.startswith("SEE "):
        return "Unverified / Redacted on Public GIS"
    if any(k in up for k in [
        "COUNTY", "CITY OF", "TOWN OF", "STATE OF", "UNITED STATES", "COMMISSIONERS",
        "HOUSING AUTHORITY", "BOARD OF EDUCATION", "MUNICIPAL", "VILLAGE OF", "SCHOOL DIST",
        "CHURCH", "MINISTR", "DIOCESE", "LAND BANK", "POA", "HOA", "FFBCCI", "PROPERTY OWNERS",
    ]):
        return "Public / Municipal / POA / Exempt"
    if any(k in up for k in [
        "TRUST", "TRUSTEE", "ESTATE", "HEIRS", "ET AL", "SUCCESSOR", "DECEASED",
        "EXECUTOR", "REVOCABLE", "IRREVOCABLE", "LIVING TR", "FAM TR",
    ]):
        return "Trust / Estate / Joint Heirs"
    if any(k in up for k in [
        "LLC", "L.L.C", "INC", "CORP", "COMPANY", "CO.", "LTD", "LP", "L.P.",
        "LLP", "GROUP", "PARTNERS", "HOLDINGS", "PROPERTIES", "INVESTMENT",
        "DEVELOPMENT", "VENTURES", "CAPITAL", "REALTY", "BANK", "ASSOCIATION",
    ]):
        return "Corporate Entity (LLC / Corp)"
    return "Individual / Private Party"


def _build_nationwide_title_links(
    state: str,
    county: str,
    city: str,
    apn: str,
    owner: str,
    lat: float,
    lon: float,
    assessor_url: str = "",
    treasurer_url: str = "",
    sos_url: str = "",
    state_name: str = "",
) -> Dict[str, str]:
    st = str(state or "").upper().strip()
    st_label = state_name or st
    c_clean = re.sub(r"\s+(County|Parish|Borough)$", "", str(county or "").strip(), flags=re.I).strip()
    loc_label = f"{city}, {st_label}" if (st == "CT" and city) else (f"{c_clean} County {st_label}" if c_clean and c_clean.lower() not in ("unknown", "county") else st_label)

    q_rec = urllib.parse.quote(f"{loc_label} register of deeds recorder land records online search")
    q_tax = urllib.parse.quote(f"{loc_label} tax collector delinquent property tax lookup {apn if apn and apn != 'N/A' else ''}".strip())
    q_crt = urllib.parse.quote(f"{loc_label} clerk of court liens judgments probate search")
    q_code = urllib.parse.quote(f"{city or c_clean} {st} code enforcement mowing demolition liens phone")

    st_portal = STATE_LAND_RECORDS_PORTALS.get(st, {})
    links: Dict[str, str] = {
        "state_recorder_label": st_portal.get("label", f"NETR {st} Public Records"),
        "state_recorder_url": st_portal.get("url", f"https://publicrecords.netronline.com/state/{st}" if st else "https://publicrecords.netronline.com/"),
        "state_courts_label": st_portal.get("courts_label", f"{st} Court Records Search"),
        "state_courts_url": st_portal.get("courts_url", f"https://www.google.com/search?q={q_crt}"),
        "netr_county_url": f"https://publicrecords.netronline.com/state/{st}" if st else "https://publicrecords.netronline.com/",
        "county_recorder_search": f"https://www.google.com/search?q={q_rec}",
        "county_tax_search": treasurer_url or f"https://www.google.com/search?q={q_tax}",
        "county_code_search": f"https://www.google.com/search?q={q_code}",
        "pacer_url": "https://pacer.uscourts.gov/",
        "fema_msc_url": "https://msc.fema.gov/portal/home",
        "nwi_mapper_url": "https://fwsprimary.wim.usgs.gov/wetlands/apps/wetlands-mapper/",
        "assessor_url": assessor_url or "",
        "sos_url": sos_url or "",
        "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={lat},{lon}" if (lat and lon) else "",
    }
    if owner and owner not in ("N/A", "Unknown") and not owner.upper().startswith("SEE "):
        q_own = urllib.parse.quote(f'"{owner}" {c_clean} {st} deed OR lien OR probate')
        links["owner_public_notice_search"] = f"https://www.google.com/search?q={q_own}"
    return links


def analyze_nationwide_title(
    subj: Dict[str, Any],
    tax_info: Optional[Dict[str, Any]] = None,
    deed_hint: str = "",
) -> Dict[str, Any]:
    """
    Nationwide (50-State + DC) Tier-1 Preliminary Public-Record Title Screen &
    Auto-Filled 5-Point Pre-Purchase Lot Checklist.
    Zero external network calls — runs deterministically on already-fetched parcel data.
    NOTE: Tier-1 public-record screen only; does NOT replace a licensed title search or Owner's Title Insurance.
    """
    tax_info = tax_info or {}
    state = str(subj.get("state") or "MD").upper().strip()
    county = str(subj.get("county") or subj.get("jurisdiction") or "County").strip()
    county = re.sub(r"\s+(County|Parish|Borough)$", "", county, flags=re.I).strip() or "County"
    city = str(subj.get("city") or "").strip()
    apn = str(subj.get("apn") or subj.get("parcel") or subj.get("account_id") or subj.get("state_parcel_id") or "N/A").strip()
    address = str(subj.get("full_location") or subj.get("situs_address") or subj.get("address") or f"{county} County, {state}").strip()
    owner = str(tax_info.get("owner_of_record") or subj.get("owner") or subj.get("owners_tyler") or "N/A").strip()
    mailing = str(subj.get("mailing_address") or "").strip()
    is_absentee = bool(subj.get("is_absentee", False))

    # Optional state statutory metadata from nationwide_engine (lazy import to avoid circular dependency)
    st_meta: Dict[str, Any] = {}
    is_disclosure = True
    try:
        from nationwide_engine import US_STATES_50
        st_meta = US_STATES_50.get(state, {})
        if st_meta:
            is_disclosure = bool(st_meta.get("disclosure", True))
    except Exception:
        pass
    state_name = st_meta.get("name", state)
    regime_key = st_meta.get("regime", "")
    quiet_title_note = st_meta.get("quiet_title", "Verify title insurability & Quiet Title / TTS requirement with a local title company.")

    # Values & dimensions
    land_val = _safe_float_ts(subj.get("land_val"))
    imp_val = _safe_float_ts(subj.get("imp_val"))
    county_val = _safe_float_ts(
        subj.get("county_val") or subj.get("actual_val") or subj.get("total_actual_val") or subj.get("assessed_val")
    ) or (land_val + imp_val)
    is_vacant = bool(subj.get("is_vacant", imp_val <= 1000))
    acres = _safe_float_ts(subj.get("acres"))
    dims_ft = str(subj.get("dims_ft") or (f"{acres:.2f} acres" if acres > 0 else "See County Plat")).strip()
    min_side_ft = _safe_float_ts(subj.get("min_side_ft"), default=999.0)
    zoning = str(subj.get("zoning") or subj.get("prop_type") or "N/A").strip()
    subdiv = str(subj.get("subdivision") or subj.get("subd") or "").strip()
    legal = str(subj.get("legal") or subj.get("legal_tyler") or "").strip()
    fema = str(subj.get("fema") or "Unchecked").strip()
    wetland = str(subj.get("wetland") or "Unchecked").strip()
    risk_flags_in = [str(x) for x in (subj.get("risk_flags") or []) if x]
    collector_phone = str(subj.get("collector_phone") or "County Treasurer/Collector").strip()
    lat = _safe_float_ts(subj.get("lat"))
    lon = _safe_float_ts(subj.get("lon"))
    tax_billed = _safe_float_ts(subj.get("total_billed"))
    face_amount = _safe_float_ts(subj.get("face_amount") or tax_info.get("total_lien_due"))
    tax_sale_flag = bool(
        subj.get("tax_sale_flag")
        or tax_info.get("tax_sale_flag")
        or face_amount > 0
        or subj.get("sale_no")
    )

    # Deed book / page / prior chain extraction
    deed_book = clean_val(subj.get("deed_book") or subj.get("liber"))
    deed_page = clean_val(subj.get("deed_page") or subj.get("folio"))
    prior_book = clean_val(subj.get("prior_deed_book") or subj.get("prior_liber"))
    prior_page = clean_val(subj.get("prior_deed_page") or subj.get("prior_folio"))
    if deed_book == "N/A" and legal:
        m_bp = re.search(r"(?:Book/Pg|Book|Liber|Vol)\s*[:#]?\s*([A-Za-z0-9]+)\s*[/\-:,]\s*(?:Pg|Page|Folio)?\s*([A-Za-z0-9]+)", legal, flags=re.I)
        if m_bp:
            deed_book, deed_page = m_bp.group(1), m_bp.group(2)

    sale_price = _safe_float_ts(subj.get("last_sale_price") if subj.get("last_sale_price") is not None else subj.get("sale_price"), default=-1.0)
    sale_date = clean_val(subj.get("last_sale_date") or subj.get("sale_date"))
    if sale_price <= 0 and sale_date == "N/A":
        sale_price_known = False
    elif sale_price == 0 and sale_date != "N/A":
        sale_price_known = True
    elif sale_price > 0:
        sale_price_known = True
    else:
        sale_price_known = False

    raw_deed_text = deed_hint or str(subj.get("deed_type") or "").strip()
    deed_info = classify_deed_type(raw_text=raw_deed_text, state_code=state, is_tax_sale=tax_sale_flag)
    entity_type = _detect_owner_entity_type(owner)

    # Out-of-state absentee check
    is_out_of_state = False
    if mailing and "SEE " not in mailing.upper():
        m_st = re.search(r"\b([A-Z]{2})\s+\d{5}\b", mailing.upper())
        if m_st and m_st.group(1) != state:
            is_out_of_state = True
            is_absentee = True

    # ==================== SCORING (0-100) ====================
    score = 92
    positives: List[str] = []
    risks: List[str] = []

    # 1. Deed Reference & Chain
    has_book_page = (deed_book != "N/A" and deed_page != "N/A")
    has_prior_bp = (prior_book != "N/A" and prior_page != "N/A")
    if has_book_page:
        positives.append(f"Recorded deed reference indexed (Book/Liber {deed_book} / Page {deed_page}).")
        if has_prior_bp:
            score += 4
            positives.append(f"Prior chain link indexed (Book {prior_book} / Page {prior_page}).")
    elif sale_date != "N/A":
        score -= 6
        positives.append(f"Last transfer date recorded ({sale_date}); pull full Book/Page at County Recorder.")
    else:
        score -= 14
        risks.append("No deed Book/Page or transfer date in public GIS — verify chain directly with County Recorder.")

    # 2. Deed Type & Warranty Risk
    score += int(deed_info.get("score_delta", 0))
    if deed_info["key"] == "general_warranty":
        positives.append("General Warranty Deed (LOW risk) — broadest seller title protection.")
    elif deed_info["key"] == "special_warranty":
        positives.append("Special / Limited Warranty Deed (MEDIUM risk) — acceptable with clean search + Owner's Title Insurance.")
    elif deed_info["key"] == "bargain_sale":
        risks.append("Bargain & Sale Deed (MEDIUM-HIGH risk) — little/no warranty; deep due diligence required.")
    elif deed_info["key"] == "quitclaim":
        risks.append("Quitclaim Deed (HIGH risk) — zero title warranty; verify seller ownership, liens & target <=25% EMV.")
    elif deed_info["key"] == "tax_foreclosure":
        risks.append(f"Tax / Trustee / Foreclosure Deed (HIGH risk) — buy only at deep discount after title review ({'confirmed' if deed_info['confirmed'] else 'inferred from tax sale'}).")
    else:
        risks.append("Deed instrument unconfirmed on free GIS — insist on General/Special Warranty + Owner's Title Insurance (or price for auction risk).")

    # 3. Last Sale Consideration (Non-Disclosure aware!)
    if sale_price_known:
        if sale_price == 0:
            if is_disclosure:
                score -= 12
                risks.append(f"$0 nominal consideration ({sale_date}): family/gift/estate/LLC transfer — audit heirship & liens.")
            else:
                positives.append(f"Non-Disclosure State ({state}) — $0/blank public sale price is normal; confirm comps via MLS/realtor.")
        elif county_val > 15000 and sale_price < 1000:
            score -= 8
            risks.append(f"Sub-market last sale (${sale_price:,.0f} vs ${county_val:,.0f} value) — possible non-arms-length conveyance.")
        else:
            positives.append(f"Recorded sale consideration: ${sale_price:,.0f}" + (f" ({sale_date})." if sale_date != "N/A" else "."))
    elif not is_disclosure:
        positives.append(f"Non-Disclosure State ({state}) — deed sale prices are private by statute (no penalty applied).")
    else:
        score -= 4
        risks.append("Last sale price not exposed in free GIS feed — check County Recorder / clerk index.")

    # 4. Owner Entity & Absentee Profile
    if "Estate" in entity_type or "Trust" in entity_type:
        score -= 12
        risks.append("Trust / Estate / Heirs ownership — verify probate letters, death certificates, or trustee authority.")
    elif "Public / Municipal" in entity_type:
        score -= 14
        risks.append("Public / Municipal / POA ownership flagged — may be tax-forfeited, HOA-repossessed, or dedicated common area.")
    elif "Corporate" in entity_type:
        positives.append("Corporate/LLC owner — verify active standing & signing authority on State SOS registry.")
    elif "Unverified" in entity_type:
        score -= 5
        risks.append("Owner name redacted or unavailable in statewide GIS — confirm current owner on County Assessor/Collector.")
    else:
        positives.append("Individual / private-party owner of record.")

    if is_out_of_state:
        score -= 5
        risks.append("Out-of-state absentee mailing address — check for missed tax notices or unprobated estate.")

    # 5. Plat / Legal Description & Narrow Sliver Detection
    legal_low = legal.lower()
    is_sliver = False
    if 0 < min_side_ft < 45:
        is_sliver = True
    elif re.search(r"\b(strip|sliver|spite|off south side|off north side|off east side|off west side|22'|20'|15'|10')\b", legal_low):
        is_sliver = True

    if is_sliver:
        score -= 22
        risks.append(f"NARROW SLIVER / STRIP RISK ({dims_ft}) — verify minimum buildable width before bidding!")
    elif subdiv or re.search(r"\b(lot|blk|block|sub|add|addition|plat|unit|mbl)\b", legal_low):
        positives.append(f"Platted parcel / lot reference identified ({subdiv or 'Lot/Block/MBL'}).")
    else:
        score -= 8
        risks.append("Unplatted / minimal legal description — verify boundary survey & deeded access easement.")

    # 6. Tax Delinquency, Flood, Wetland & Known Trap Flags
    if tax_sale_flag:
        score -= 18
        lien_note = f" (${face_amount:,.2f} lien/face)" if face_amount > 0 else ""
        risks.append(f"ACTIVE TAX SALE / DELINQUENCY{lien_note} — verify redemption window & surviving municipal liens.")

    fema_up = fema.upper()
    is_flood_severe = any(tok in fema_up for tok in ("FLOODWAY", "ZONE VE", "ZONE AE", "ZONE AO", "ZONE AH")) or bool(re.search(r"\bZONE A\b", fema_up))
    is_flood_clear = "ZONE X" in fema_up and not is_flood_severe
    if is_flood_severe:
        score -= 12
        risks.append(f"High-risk FEMA floodplain ({fema}) — verify buildable pad elevation & flood insurance cost.")
    elif is_flood_clear:
        positives.append(f"FEMA flood check clear ({fema}).")

    wet_low = wetland.lower()
    is_wetland = any(tok in wet_low for tok in ("pem", "pfo", "pss", "pub", "wetland", "riverine", "emergent", "forested")) and "none" not in wet_low and "no wetland" not in wet_low and "0 " not in wet_low and "clear" not in wet_low
    is_wetland_clear = any(tok in wet_low for tok in ("none", "no wetland", "clear", "dry"))
    if is_wetland:
        score -= 10
        risks.append(f"USFWS NWI wetland overlap ({wetland}) — verify upland envelope before buying.")
    elif is_wetland_clear:
        positives.append("No USFWS NWI wetlands mapped on parcel.")

    trap_flags = []
    for rf in risk_flags_in:
        rf_l = rf.lower()
        if any(k in rf_l for k in ("poa", "hoa", "fairfield", "sid", "cherokee", "mineral", "special", "sliver", "unbuildable", "demo", "condemn", "split")):
            trap_flags.append(rf)
            score -= 6
    for tf in trap_flags[:3]:
        risks.append(f"Trap Alert: {tf}")

    score = max(0, min(100, int(round(score))))
    if score >= 85:
        grade, badge, grade_desc = "A", "🟢", "Clean Preliminary Profile (Still Verify Official Title)"
    elif score >= 70:
        grade, badge, grade_desc = "B", "🟢", "Good Preliminary Profile (Standard Title Checks)"
    elif score >= 55:
        grade, badge, grade_desc = "C", "🟡", "Moderate Risk (Curative / Verification Needed)"
    elif score >= 40:
        grade, badge, grade_desc = "D", "🟠", "High Risk (Clouded Deed / Traps / Deep Discount Only)"
    else:
        grade, badge, grade_desc = "F", "🔴", "Severe Risk (Multiple Major Red Flags — Stop & Audit)"

    # ==================== RECOMMENDED TITLE TIER BY VALUE ====================
    if county_val > 0 and county_val < 5000:
        recommended_tier = "Sub-$5k Lot: Free Tier-1 Screen + County Collector & Code Call ($0)"
    elif county_val >= 5000 and county_val < 25000:
        recommended_tier = "$5k–$25k Lot: Order O&E / 2-Owner Current Search ($75–$175) before wiring"
    elif county_val >= 25000:
        recommended_tier = "$25k+ Property: Close via Title Co. w/ Full 30–60 Yr Abstract + Owner's Policy"
    else:
        recommended_tier = "Verify County Value -> O&E Search ($75–$175) or Full Title Co. Policy"

    # ==================== AUTO-FILLED 5-POINT PRE-PURCHASE CHECKLIST ====================
    # Item 1: Get a title search
    if has_book_page and has_prior_bp:
        c1_status, c1_icon = "VERIFY", "🟡"
        c1_detail = f"Book {deed_book}/Pg {deed_page} + Prior {prior_book}/{prior_page} found in GIS. {recommended_tier}."
    elif has_book_page:
        c1_status, c1_icon = "VERIFY", "🟡"
        c1_detail = f"Book {deed_book}/Pg {deed_page} indexed (prior chain needs recorder pull). {recommended_tier}."
    elif sale_date != "N/A":
        c1_status, c1_icon = "VERIFY", "❓"
        c1_detail = f"Last transfer {sale_date}, no Book/Pg in GIS. Pull recorder index; {recommended_tier}."
    else:
        c1_status, c1_icon = "WARN", "⚠️"
        c1_detail = f"Deed ref unindexed in free GIS. Run official search first — {recommended_tier}."

    # Item 2: Ask if Owner's Title Insurance is available
    if deed_info["key"] in ("tax_foreclosure", "quitclaim"):
        c2_status, c2_icon = "WARN", "⚠️"
        c2_detail = f"{deed_info['short']} Deed = NOT immediately insurable. Budget Quiet Title ($2.5k–$4.5k) / TTS for retail exit, or sell Cash QC/CFD."
    elif deed_info["key"] == "bargain_sale":
        c2_status, c2_icon = "VERIFY", "⚠️"
        c2_detail = "Bargain & Sale gives little/no warranty — confirm title co. will issue ALTA Owner's Policy before closing."
    elif deed_info["key"] == "general_warranty":
        c2_status, c2_icon = "PASS", "✅"
        c2_detail = "General Warranty — confirm ALTA Owner's Title Insurance commitment ($0 prior-lien exceptions)."
    elif deed_info["key"] == "special_warranty":
        c2_status, c2_icon = "VERIFY", "🔵"
        c2_detail = "Special/Limited Warranty — acceptable ONLY with clean search + Owner's Title Insurance."
    else:
        c2_status, c2_icon = "VERIFY", "❓"
        c2_detail = f"Confirm deed type & Owner's Title Insurance w/ closing co. ({quiet_title_note[:95]})"

    # Item 3: Check liens, taxes, easements, and access
    c3_notes = []
    if tax_sale_flag:
        c3_notes.append(f"ACTIVE tax sale{' ($' + f'{face_amount:,.0f})' if face_amount > 0 else ''}")
    if tax_billed > 0:
        c3_notes.append(f"Annual tax ~${tax_billed:,.0f}")
    if trap_flags:
        c3_notes.append(f"{len(trap_flags)} POA/SID/trap alert(s)")
    if c3_notes:
        c3_status, c3_icon = "WARN", "⚠️"
        c3_detail = "; ".join(c3_notes) + f". Verify back taxes, municipal/demo liens, PACER & easements ({collector_phone})."
    else:
        c3_status, c3_icon = "VERIFY", "❓"
        c3_detail = f"No tax-sale flag loaded. Call {collector_phone} for taxes, code/demo liens, POA/SID, PACER & easements."

    # Item 4: Verify zoning and buildability
    bldg_bits = [f"Zoning: {zoning[:32]}", f"{acres:.2f} ac" if acres > 0 else "Size: check plat", f"FEMA: {fema[:22]}"]
    if is_wetland:
        bldg_bits.append(f"Wetland: {wetland[:18]}")
    elif is_wetland_clear:
        bldg_bits.append("Wetland: Clear")
    if is_sliver:
        c4_status, c4_icon = "FAIL", "🔴"
        c4_detail = f"SLIVER RISK ({dims_ft})! " + " | ".join(bldg_bits)
    elif is_flood_severe or is_wetland:
        c4_status, c4_icon = "WARN", "⚠️"
        c4_detail = " | ".join(bldg_bits) + " — verify buildable upland envelope & setbacks."
    elif is_flood_clear and is_wetland_clear and acres > 0:
        c4_status, c4_icon = "PASS", "✅"
        c4_detail = " | ".join(bldg_bits) + " — confirm min sq ft & setbacks w/ county P&Z."
    else:
        c4_status, c4_icon = "VERIFY", "❓"
        c4_detail = " | ".join(bldg_bits) + " — verify zoning rules, setbacks & buildability."

    # Item 5: Confirm utilities, septic, and road access
    if not is_vacant and imp_val > 5000:
        c5_status, c5_icon = "VERIFY", "🟡"
        c5_detail = f"Improved parcel (Imp ${imp_val:,.0f}) — confirm water/sewer or septic inspection, power & public road."
    else:
        c5_status, c5_icon = "VERIFY", "❓"
        c5_detail = "Vacant lot — verify physical road on satellite (not paper road), power distance & water/sewer or perc test."

    checklist = [
        {"num": 1, "title": "Get a title search", "status": c1_status, "icon": c1_icon, "detail": c1_detail},
        {"num": 2, "title": "Ask if Owner's Title Insurance is available", "status": c2_status, "icon": c2_icon, "detail": c2_detail},
        {"num": 3, "title": "Check liens, taxes, easements, and access", "status": c3_status, "icon": c3_icon, "detail": c3_detail},
        {"num": 4, "title": "Verify zoning and buildability", "status": c4_status, "icon": c4_icon, "detail": c4_detail},
        {"num": 5, "title": "Confirm utilities, septic, and road access", "status": c5_status, "icon": c5_icon, "detail": c5_detail},
    ]

    # Required Contingencies
    contingencies = [
        "Confirm exact deed instrument before binding bid/signature (prefer General or Special Warranty).",
        "Obtain ALTA Owner's Title Insurance commitment ($0 unapproved lien exceptions) on conventional purchases.",
        f"Verify zero unpaid property taxes, municipal mowing/demo liens, special assessments & POA/SID balances ({collector_phone}).",
    ]
    if deed_info["key"] in ("tax_foreclosure", "quitclaim"):
        contingencies.append("Auction / Quitclaim Exit: Factor Quiet Title ($2.5k–$4.5k) or TTS — OR sell AS-IS via Cash Quitclaim / Contract for Deed.")
    if "Estate" in entity_type or "Trust" in entity_type:
        contingencies.append("Require certified probate letters / Letters of Administration / trustee certification.")
    if is_sliver:
        contingencies.append("STOP: Verify county minimum buildable lot width & setback variance before paying $1.")

    links = _build_nationwide_title_links(
        state=state,
        county=county,
        city=city,
        apn=apn,
        owner=owner,
        lat=lat,
        lon=lon,
        assessor_url=str(subj.get("assessor_url") or subj.get("assessor_link") or ""),
        treasurer_url=str(subj.get("treasurer_url") or subj.get("treasurer_link") or ""),
        sos_url=str(subj.get("sos_url") or st_meta.get("sos_url") or ""),
        state_name=state_name,
    )

    return {
        "tier": "Tier-1 Preliminary Public-Record Screen",
        "is_insurable_search": False,
        "disclaimer": "Preliminary automated screen from public GIS only — NOT a licensed title search or Owner's Title Insurance.",
        "state": state,
        "state_name": state_name,
        "county": county,
        "city": city,
        "apn": apn,
        "address": address,
        "owner_of_record": owner,
        "entity_type": entity_type,
        "is_absentee": is_absentee,
        "is_out_of_state": is_out_of_state,
        "is_disclosure_state": is_disclosure,
        "regime": regime_key,
        "score": score,
        "grade": grade,
        "badge": badge,
        "grade_desc": grade_desc,
        "deed": deed_info,
        "current_deed": {
            "book": deed_book,
            "page": deed_page,
            "prior_book": prior_book,
            "prior_page": prior_page,
            "sale_date": sale_date,
            "sale_price": sale_price if sale_price_known else None,
            "sale_price_str": f"${sale_price:,.0f}" if sale_price_known else ("Private (Non-Disclosure)" if not is_disclosure else "N/A"),
        },
        "recommended_tier": recommended_tier,
        "decision_tree_verdict": deed_info["decision_rule"],
        "best_practical_rule": BEST_PRACTICAL_DEED_RULE,
        "footnote": TITLE_INSURANCE_FOOTNOTE,
        "checklist": checklist,
        "positive_factors": positives,
        "risk_factors": risks,
        "recommended_contingencies": contingencies,
        "quiet_title_note": quiet_title_note,
        "links": links,
    }


def format_deed_checklist_guide_html(deed_query: str = "") -> str:
    """
    Telegram HTML card for /deed and /checklist (no parcel).
    If `deed_query` names a specific deed (e.g. 'quitclaim', 'tax', 'special'), returns a deep-dive card.
    """
    esc = _html.escape
    dq = str(deed_query or "").strip()
    if dq:
        d = classify_deed_type(dq)
        if d.get("confirmed"):
            return (
                f"📜 <b>DEED GUIDE — {d['badge']} {esc(d['name'].upper())}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>Protection Rank:</b> <b>#{d['rank']} of 5</b> ({esc(d['protection_tagline'])})\n"
                f"• <b>Title Risk Level:</b> <b>{esc(d['risk_level'])}</b>\n"
                f"• <b>What Seller Promises:</b> {esc(d['seller_promise'])}\n"
                f"• <b>Old Title Problems Covered?:</b> <b>{esc(d['old_title_protection'])}</b>\n"
                f"• <b>Good for Buying a Lot?:</b> <b>{esc(d['good_for_lot'])}</b>\n"
                f"• <b>Decision Verdict:</b> <i>{esc(d['decision_rule'])}</i>\n"
                f"• <b>Typical Channel:</b> {esc(d['typical_channel'])}\n"
                f"• <b>Pricing / Discount Target:</b> {esc(d['discount_target'])}\n\n"
                "✅ <b>BEFORE YOU BUY ANY LOT (5 CHECKS):</b>\n"
                "1️⃣ Get a title search\n"
                "2️⃣ Ask if Owner's Title Insurance is available\n"
                "3️⃣ Check liens, taxes, easements, and access\n"
                "4️⃣ Verify zoning and buildability\n"
                "5️⃣ Confirm utilities, septic, and road access\n\n"
                f"🛡️ <i>{esc(TITLE_INSURANCE_FOOTNOTE)}</i>\n"
                "💡 <i>Run on any parcel:</i> <code>/title &lt;Address or APN&gt; deed:" + esc(d["key"].split("_")[0]) + "</code> | <code>/deed</code> <i>for all 5</i>"
            )

    lines = [
        "📜 <b>WHICH DEED SHOULD YOU ACCEPT WHEN BUYING A LOT?</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "🛡️ <b>BUYER PROTECTION (HIGHEST → LOWEST):</b>",
        "1️⃣ 🟢 <b>General Warranty Deed</b> — <i>LOW Risk</i>\n"
        "   • Broad warranties | Old issues: <b>YES</b> → <b>BEST CHOICE</b>",
        "2️⃣ 🔵 <b>Special / Limited Warranty</b> — <i>MEDIUM Risk</i>\n"
        "   • Seller's period only | Old issues: <b>NO</b> → <b>YES, if insured &amp; clean search</b>",
        "3️⃣ 🟡 <b>Bargain &amp; Sale Deed</b> — <i>MED-HIGH Risk</i>\n"
        "   • Little/no warranty | Old issues: <b>USUALLY NO</b> → <b>MAYBE (deep DD only)</b>",
        "4️⃣ 🟠 <b>Quitclaim Deed</b> — <i>HIGH Risk</i>\n"
        "   • Current interest only | Old issues: <b>NO</b> → <b>USUALLY AVOID</b>",
        "5️⃣ 🔴 <b>Tax / Trustee / Foreclosure Deed</b> — <i>HIGH Risk</i>\n"
        "   • Legal process, no warranty | Old issues: <b>NO</b> → <b>ONLY at discount + title review</b>",
        "",
        "🎯 <b>QUICK SELECTION DECISION TREE:</b>",
        "• General Warranty + Title Ins.? → <b>SELECT THIS</b>",
        "• Else Special Warranty + Clean Search + Title Ins.? → <b>ACCEPTABLE</b>",
        "• Else Bargain &amp; Sale / Tax / Auction Deed? → <b>BUY ONLY if deeply discounted + title/attorney review</b>",
        "• Quitclaim only? → <b>AVOID</b> unless family transfer, title cleanup, or deep wholesale risk is understood",
        "",
        "☑️ <b>BEFORE YOU BUY ANY LOT (MANDATORY 5 CHECKS):</b>",
        "☐ <b>1.</b> Get a title search <i>(O&amp;E $75–$175 for $5k–$25k | Full abstract $25k+)</i>",
        "☐ <b>2.</b> Ask if <b>Owner's Title Insurance</b> is available",
        "☐ <b>3.</b> Check liens, taxes, easements, and access <i>(+ PACER bankruptcy)</i>",
        "☐ <b>4.</b> Verify zoning and buildability <i>(reject slivers &lt;45 ft, check FEMA/wetland)</i>",
        "☐ <b>5.</b> Confirm utilities, septic, and physical road access",
        "",
        f"📌 <b>Best Practical Rule:</b> <i>{esc(BEST_PRACTICAL_DEED_RULE)}</i>",
        f"💡 <i>Important: {esc(TITLE_INSURANCE_FOOTNOTE)}</i>",
        "",
        "🔎 <b>Live Commands:</b> <code>/deed quitclaim</code> | <code>/deed tax</code> | <code>/checklist &lt;Address/APN&gt;</code> | <code>/title &lt;Address/APN&gt;</code>",
    ]
    return "\n".join(lines)


def format_compact_checklist_telegram_html(title_res: Dict[str, Any], q_hint: str = "") -> str:
    """Compact ~8-line investor-only HTML checklist block for /comp and /parcel cards."""
    esc = _html.escape
    d = title_res["deed"]
    cl = title_res["checklist"]
    lines = [
        f"☑️ <b>PRE-BUY 5-PT CHECKLIST &amp; TIER-1 TITLE ({title_res['badge']} {title_res['score']}/100 Gr {title_res['grade']}):</b>",
        f"• <b>Deed Tier:</b> {d['badge']} <b>{esc(d['short'])}</b> ({esc(d['risk_level'])}) | <i>{esc(title_res['recommended_tier'].split(':')[0])}</i>",
    ]
    short_labels = {
        1: "Title Search",
        2: "Title Insurance",
        3: "Liens/Taxes/Access",
        4: "Zoning/Build",
        5: "Utilities/Road",
    }
    for item in cl:
        lbl = short_labels.get(item["num"], item["title"])
        det = item["detail"]
        if len(det) > 84:
            det = det[:81].rstrip() + "..."
        lines.append(f"  {item['icon']} <b>{item['num']}. {lbl}:</b> {esc(det)}")
    if q_hint:
        lines.append(f"• <i>Full screen:</i> <code>/title {esc(q_hint)}</code> | <code>/deed</code> <i>(not title insurance)</i>")
    else:
        lines.append("• <i>Preliminary public screen only — run</i> <code>/deed</code> <i>for rules</i>")
    return "\n".join(lines)


def format_compact_checklist_telegram_md(title_res: Dict[str, Any], q_hint: str = "") -> str:
    """Compact pure-Markdown investor-only checklist block for Maryland SDAT cards."""
    d = title_res["deed"]
    cl = title_res["checklist"]
    short_labels = {
        1: "Title Search",
        2: "Title Insurance",
        3: "Liens/Taxes/Access",
        4: "Zoning/Build",
        5: "Utilities/Road",
    }
    lines = [
        f"☑️ *PRE-BUY 5-PT CHECKLIST ({title_res['badge']} {title_res['score']}/100 Grade {title_res['grade']}):*",
        f"• *Deed Tier:* {d['badge']} *{d['short']}* ({d['risk_level']})",
    ]
    for item in cl:
        lbl = short_labels.get(item["num"], item["title"])
        det = item["detail"].replace("*", "").replace("_", " ").replace("`", "")
        if len(det) > 82:
            det = det[:79].rstrip() + "..."
        lines.append(f"  {item['icon']} *{item['num']}. {lbl}:* {det}")
    lines.append(f"• _Rule: General > Special Warranty > B&S > QC/Tax. Run `/deed` for guide._")
    return "\n".join(lines)


def format_nationwide_title_telegram_html(subj: Dict[str, Any], title_res: Dict[str, Any]) -> str:
    """Full rich 50-State Tier-1 Preliminary Title Screen & Auto-Filled 5-Point Lot Checklist (HTML)."""
    esc = _html.escape
    d = title_res["deed"]
    cd = title_res["current_deed"]
    lk = title_res["links"]
    st = title_res["state"]
    st_name = title_res["state_name"]
    county = title_res["county"]

    bp_str = f"Book <code>{esc(cd['book'])}</code> / Page <code>{esc(cd['page'])}</code>" if (cd["book"] != "N/A" and cd["page"] != "N/A") else "<i>Unindexed in free GIS — pull at Recorder</i>"
    prior_str = f"Book <code>{esc(cd['prior_book'])}</code> / Page <code>{esc(cd['prior_page'])}</code>" if (cd["prior_book"] != "N/A" and cd["prior_page"] != "N/A") else "<i>Pull 30-yr grantor index at Recorder</i>"
    disc_badge = "🔓 Disclosure" if title_res["is_disclosure_state"] else "🔒 Non-Disclosure"

    lines = [
        f"📜 <b>TIER-1 TITLE SCREEN &amp; LOT CHECKLIST — {esc(st_name.upper())} ({esc(st)})</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>Property:</b> <code>{esc(title_res['address'])}</code>",
        f"🏛️ <b>County:</b> {esc(county)} County, {esc(st)} | {disc_badge}",
        f"🏷️ <b>APN / Parcel ID:</b> <code>{esc(title_res['apn'])}</code>",
        f"👤 <b>Owner:</b> <code>{esc(title_res['owner_of_record'])}</code>",
        f"🏢 <b>Entity:</b> {esc(title_res['entity_type'])}" + (" • <i>Out-of-State Absentee</i> 🎯" if title_res["is_out_of_state"] else (" • <i>Absentee</i>" if title_res["is_absentee"] else "")),
        "",
        f"🎯 <b>PRELIMINARY TITLE SCORE: {title_res['badge']} {title_res['score']}/100 (Grade {title_res['grade']})</b>",
        f"• <i>{esc(title_res['grade_desc'])}</i>",
        f"• <b>Deed Instrument:</b> {d['badge']} <b>{esc(d['name'])}</b> — Risk: <b>{esc(d['risk_level'])}</b>",
        f"• <b>Decision Verdict:</b> <i>{esc(title_res['decision_tree_verdict'])}</i>",
        f"• <b>Recommended Search Tier:</b> <b>{esc(title_res['recommended_tier'])}</b>",
        "",
        "📑 <b>PUBLIC DEED &amp; TRANSFER SNAPSHOT:</b>",
        f"• <b>Current Deed Ref:</b> {bp_str}",
        f"• <b>Prior Chain Link:</b> {prior_str}",
        f"• <b>Last Transfer:</b> <code>{esc(cd['sale_date'])}</code> | <b>Price:</b> <b>{esc(cd['sale_price_str'])}</b>",
        "",
        "☑️ <b>BEFORE YOU BUY — AUTO-FILLED 5-POINT CHECKLIST:</b>",
    ]
    for item in title_res["checklist"]:
        lines.append(f"{item['icon']} <b>{item['num']}. {esc(item['title'])}:</b> {esc(item['detail'])}")

    lines.append("")
    lines.append("🔍 <b>KEY AUDIT FINDINGS:</b>")
    for p in title_res["positive_factors"][:3]:
        lines.append(f"  ✅ {esc(p[:110])}")
    for r in title_res["risk_factors"][:4]:
        lines.append(f"  ⚠️ {esc(r[:115])}")

    lines.append("")
    lines.append("🛡️ <b>KEY CONTINGENCIES:</b>")
    for c in title_res["recommended_contingencies"][:2]:
        lines.append(f"  • {esc(c[:115])}")

    link_items = [
        f"<a href=\"{esc(lk['state_recorder_url'])}\">{esc(lk['state_recorder_label'][:24])}</a>",
        f"<a href=\"{esc(lk['county_recorder_search'])}\">Recorder</a>",
        f"<a href=\"{esc(lk['county_tax_search'])}\">Tax Collector</a>",
        f"<a href=\"{esc(lk['state_courts_url'])}\">Courts</a>",
        f"<a href=\"{esc(lk['county_code_search'])}\">Code Liens</a>",
        f"<a href=\"{esc(lk['pacer_url'])}\">PACER</a>",
        f"<a href=\"{esc(lk['netr_county_url'])}\">NETR {esc(st)}</a>",
    ]
    if lk.get("assessor_url"):
        link_items.insert(0, f"<a href=\"{esc(lk['assessor_url'])}\">Assessor</a>")
    if lk.get("sos_url"):
        link_items.append(f"<a href=\"{esc(lk['sos_url'])}\">{esc(st)} SOS</a>")
    if lk.get("google_maps_url"):
        link_items.append(f"<a href=\"{esc(lk['google_maps_url'])}\">Maps</a>")

    lines.extend([
        "",
        "🔗 <b>VERIFICATION PORTALS:</b> " + " | ".join(link_items),
        "",
        f"<i>⚠️ Tier-1 public screen only (not title insurance). {esc(title_res['footnote'])}</i>",
        f"💡 <i>Try:</i> <code>/title {esc(title_res['apn'] if title_res['apn'] != 'N/A' else title_res['address'][:24])} deed:quitclaim</code> | <code>/deed</code>",
    ])
    return "\n".join(lines)


def render_title_checklist_card_html(title_res: Optional[Dict[str, Any]]) -> str:
    """
    Render sleek dark-mode HTML card for /comp web report.
    CALLER MUST ONLY INCLUDE THIS WHEN view == 'investor' (STRICTLY HIDDEN on buyer/seller links!).
    """
    if not title_res:
        return ""
    esc = _html.escape
    d = title_res["deed"]
    cd = title_res["current_deed"]
    lk = title_res["links"]
    bp_txt = f"Book {cd['book']} / Pg {cd['page']}" if (cd["book"] != "N/A" and cd["page"] != "N/A") else "Unindexed (check Recorder)"

    rows_html = []
    for item in title_res["checklist"]:
        rows_html.append(
            f"<tr>"
            f"<td style='white-space:nowrap;font-weight:700'>{item['icon']} {item['num']}. {esc(item['title'])}</td>"
            f"<td><span style='font-size:.75rem;padding:2px 7px;border-radius:999px;background:#1e293b;border:1px solid #475569'>{esc(item['status'])}</span></td>"
            f"<td style='color:#cbd5e1;font-size:.86rem'>{esc(item['detail'])}</td>"
            f"</tr>"
        )

    risk_html = "".join(f"<li>⚠️ {esc(r)}</li>" for r in (title_res.get("risk_factors") or [])[:5])
    pos_html = "".join(f"<li>✅ {esc(p)}</li>" for p in (title_res.get("positive_factors") or [])[:4])

    btns = [
        f"<a class='btn sec' href='{esc(lk['state_recorder_url'])}' target='_blank' rel='noopener'>📜 {esc(lk['state_recorder_label'])}</a>",
        f"<a class='btn sec' href='{esc(lk['county_recorder_search'])}' target='_blank' rel='noopener'>🔎 County Recorder</a>",
        f"<a class='btn sec' href='{esc(lk['county_tax_search'])}' target='_blank' rel='noopener'>🧾 Tax Collector</a>",
        f"<a class='btn sec' href='{esc(lk['state_courts_url'])}' target='_blank' rel='noopener'>⚖️ Court Records</a>",
        f"<a class='btn sec' href='{esc(lk['pacer_url'])}' target='_blank' rel='noopener'>🏛 PACER Bankruptcy</a>",
        f"<a class='btn sec' href='{esc(lk['netr_county_url'])}' target='_blank' rel='noopener'>🗂 NETR {esc(title_res['state'])}</a>",
    ]
    if lk.get("county_code_search"):
        btns.append(f"<a class='btn sec' href='{esc(lk['county_code_search'])}' target='_blank' rel='noopener'>🚧 Code/Demo Liens</a>")

    return f"""
    <div class="card no-print" style="border-color:#6366f1;">
      <h2>☑️ Pre-Purchase 5-Point Lot Checklist &amp; Tier-1 Title Screen (Internal Only — Hidden on Buyer/Seller Links)</h2>
      <div class="grid">
        <div class="kv"><div class="k">Preliminary Title Score</div><div class="v">{title_res['badge']} {title_res['score']}/100 (Grade {esc(title_res['grade'])})</div><div class="sub">{esc(title_res['grade_desc'])}</div></div>
        <div class="kv"><div class="k">Deed Type &amp; Risk Tier</div><div class="v" style="font-size:.96rem">{d['badge']} {esc(d['short'])} ({esc(d['risk_level'])})</div><div class="sub">{esc(bp_txt)} • {esc(cd['sale_date'])}</div></div>
        <div class="kv"><div class="k">Recommended Title Search Tier</div><div class="v" style="font-size:.88rem">{esc(title_res['recommended_tier'].split(':')[0])}</div><div class="sub">{esc(title_res['recommended_tier'].split(':', 1)[-1].strip())}</div></div>
      </div>
      <p style="margin:10px 0 6px;font-size:.85rem;color:#a5b4fc;"><strong>Best Practical Rule:</strong> {esc(title_res['best_practical_rule'])} <em>({esc(title_res['footnote'])})</em></p>
      <div class="tbl-wrap" style="margin-top:8px;">
        <table>
          <thead><tr><th>Pre-Purchase Check</th><th>Status</th><th>Auto-Filled Finding / Next Action</th></tr></thead>
          <tbody>{''.join(rows_html)}</tbody>
        </table>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:10px;font-size:.84rem;color:#cbd5e1;">
        <ul class="clean-list">{pos_html}</ul>
        <ul class="clean-list">{risk_html}</ul>
      </div>
      <div class="share-bar" style="margin-top:10px;">{''.join(btns)}</div>
      <p style="margin-top:8px;font-size:.76rem;color:#94a3b8;"><em>⚠️ {esc(title_res['disclaimer'])}</em></p>
    </div>
    """


def format_checklist_wiki_section(title_res: Optional[Dict[str, Any]]) -> str:
    """Interactive Obsidian markdown checklist + Tier-1 Title Screen for saved comp reports."""
    if not title_res:
        return ""
    d = title_res["deed"]
    cd = title_res["current_deed"]
    lk = title_res["links"]
    lines = [
        "",
        "## Pre-Purchase 5-Point Lot Checklist & Tier-1 Title Screen",
        f"* **Reference Guide:** [[Deed Types and Pre-Purchase Lot Checklist]]",
        f"* **Tier-1 Title Score:** **{title_res['badge']} {title_res['score']}/100 (Grade {title_res['grade']})** — {title_res['grade_desc']}",
        f"* **Deed Instrument:** {d['badge']} **{d['name']}** (`{d['risk_level']}` Risk) | Book/Page: `{cd['book']} / {cd['page']}` | Last Sale: `{cd['sale_price_str']}` (`{cd['sale_date']}`)",
        f"* **Recommended Search Tier:** {title_res['recommended_tier']}",
        "",
    ]
    for item in title_res["checklist"]:
        lines.append(f"- [ ] **{item['num']}. {item['title']}** ({item['icon']} `{item['status']}`): {item['detail']}")
    lines.extend([
        "",
        f"* **Verification Links:** [State Land Records]({lk['state_recorder_url']}) | [County Recorder Search]({lk['county_recorder_search']}) | [Tax Collector]({lk['county_tax_search']}) | [Courts]({lk['state_courts_url']}) | [PACER]({lk['pacer_url']})",
        f"* *Disclaimer: {title_res['disclaimer']} {title_res['footnote']}*",
    ])
    return "\n".join(lines)
