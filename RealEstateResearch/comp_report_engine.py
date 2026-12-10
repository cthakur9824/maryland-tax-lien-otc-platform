"""
Automated Land & Real Estate Comp Report Engine (100% Free Live GIS + FEMA + NWI)
Supports:
  - Maryland (all 24 jurisdictions via MD iMAP / SDAT with REAL recorded deed sale prices CONSIDR1 & TRADATE!)
  - Arkansas (all 75 counties via Arkansas GIS Office Statewide Parcels + Auto Trap Detection)
  - Illinois (31 priority counties via live GIS / Cook Socrata)
  - Colorado & Indiana (live county assessor + statewide GIS)
  - Optional future plug-in via REALIE_API_KEY env var for nationwide 18-mo deed comps (3,100+ counties)

Produces:
  1. Structured Comp Report dict (Subject, Nearby Vacant Sold/Assessed Comps, Nearby Homes, FEMA/NWI, Risk Adjustments, ERV, Seller Offer MAO, Auction Ceiling, Buyer Wholesale/Retail/CFD Pricing)
  2. Rich Telegram HTML summary with 3 clickable shareable links (Investor / Buyer / Seller)
  3. Three clean, print-ready / mobile-responsive Shareable HTML Web Reports:
       - view="investor" -> Full internal deal desk (Seller MAO, Spread, Assignment vs Double Close, Share Buttons)
       - view="buyer"    -> Clean Landsswap LLC Buyer Disposition Brief (hides internal MAO & spread!)
       - view="seller"   -> Clean Landsswap LLC Seller Valuation & Cash Offer Brief (hides resale spread!)
"""

import os
import re
import math
import html
import datetime
import statistics
import urllib.parse
import requests
from typing import Dict, Any, List, Optional

from sdat_engine import (
    MD_PROPERTY_DATA_URL,
    search_maryland_property,
    web_mercator_to_latlon,
    format_date_str,
)
from multi_state_parcel_engine import (
    search_parcel_intelligent,
    parse_query_intent,
    is_non_maryland_parcel_pattern,
)
from arkansas_parcel_engine import (
    AR_GIS_PARCELS_URL,
    FEMA_NFHL_URL,
    USFWS_NWI_URL,
)
from skip_trace_engine import (
    get_owner_contact_intel,
    format_contact_section_telegram_html,
)
from nationwide_engine import (
    fetch_statewide_gis_comps,
    build_regime_decision_guidance,
    search_nationwide_property,
    parse_landportal_url,
    fetch_ct_owner_other_parcels,
    STATEWIDE_GIS_ENDPOINTS,
)
from tax_lien_checker import inspect_property_tax_status
from title_search_engine import (
    analyze_nationwide_title,
    format_compact_checklist_telegram_html,
    render_title_checklist_card_html,
    format_checklist_wiki_section,
)

BRAND_NAME = os.environ.get("COMPANY_BRAND_NAME", "Landsswap LLC")


def get_public_base_url() -> str:
    return (
        os.environ.get("RENDER_EXTERNAL_URL")
        or os.environ.get("PUBLIC_URL")
        or "https://maryland-tax-lien-otc-platform.onrender.com"
    ).strip().rstrip("/")


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if not (lat1 and lon1 and lat2 and lon2):
        return 0.0
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(min(1.0, math.sqrt(a))), 2)


def _fetch_fema_zone(lat: float, lon: float) -> str:
    if not (lat and lon):
        return "Unverified"
    try:
        r = requests.get(
            FEMA_NFHL_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "FLD_ZONE,SFHA_TF",
                "returnGeometry": "false",
                "f": "json",
            },
            timeout=8,
        ).json()
        feats = r.get("features", [])
        if feats:
            a = feats[0]["attributes"]
            return f"{a.get('FLD_ZONE')} (SFHA={a.get('SFHA_TF')})"
        return "Zone X (Unmapped)"
    except Exception:
        return "Verify on FEMA Map"


def _fetch_nwi_wetland(lat: float, lon: float) -> str:
    if not (lat and lon):
        return "None"
    try:
        r = requests.get(
            USFWS_NWI_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "distance": 15,
                "units": "esriSRUnit_Meter",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "WETLAND_TYPE",
                "returnGeometry": "false",
                "f": "json",
            },
            timeout=8,
        ).json()
        feats = r.get("features", [])
        if feats:
            w = sorted(set(x["attributes"].get("WETLAND_TYPE", "") for x in feats if x["attributes"].get("WETLAND_TYPE")))
            if w:
                return ", ".join(w)
        return "None"
    except Exception:
        return "None (Verify)"


def _build_external_comp_links(city: str, state: str, zipcode: str, lat: float, lon: float) -> Dict[str, str]:
    slug_parts = [p for p in [city, state, zipcode] if p]
    loc_slug = re.sub(r"[^a-zA-Z0-9]+", "-", " ".join(slug_parts)).strip("-").lower() or state.lower()
    zillow_sold = f"https://www.zillow.com/{loc_slug}/sold/land_type/"
    zillow_active = f"https://www.zillow.com/{loc_slug}/land/"
    redfin_q = urllib.parse.quote(f"{city} {state} {zipcode}".strip() or state)
    redfin_url = f"https://www.redfin.com/search?q={redfin_q}"
    gmaps_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lon}" if (lat and lon) else ""
    return {
        "zillow_sold": zillow_sold,
        "zillow_active": zillow_active,
        "redfin_search": redfin_url,
        "google_maps": gmaps_url,
    }


def _resolve_subject_parcel(raw_query: str) -> Optional[Dict[str, Any]]:
    """
    Resolve ANY supported parcel (Land Portal URL, MD, AR, IL, CO, IN, CT, NC, WI, NJ, MN, WV, VA, or 50-state address)
    into a standardized subject dict.
    """
    q = str(raw_query or "").strip()
    if not q:
        return None

    # 0. Land Portal property URL fast-path (decodes Base64 FIPS + APN automatically!)
    lp_info = parse_landportal_url(q)
    if lp_info:
        lp_st = lp_info.get("state") or ""
        lp_apn = lp_info.get("apn") or ""
        lp_extra = lp_info.get("extra_text") or ""
        if lp_st == "MD":
            for cand in [lp_apn, lp_extra]:
                if cand:
                    md_hits = search_maryland_property(cand)
                    if md_hits:
                        return _normalize_maryland_subject(md_hits[0])
        elif lp_st in ("AR", "IL", "CO", "IN"):
            for cand in [lp_info.get("resolved_query"), lp_apn, lp_extra]:
                if cand:
                    ms_hits = search_parcel_intelligent(cand)
                    if ms_hits:
                        return _normalize_multistate_subject(ms_hits[0])
        nw_hits = search_nationwide_property(q)
        if nw_hits:
            return _normalize_multistate_subject(nw_hits[0])
        return None

    county_hint, state_hint, cleaned_q = parse_query_intent(q)
    is_non_md = is_non_maryland_parcel_pattern(cleaned_q, county_hint=county_hint, state_hint=state_hint)

    # 1. Non-MD states (AR, IL, CO, IN)
    if is_non_md:
        ms_hits = search_parcel_intelligent(q)
        if ms_hits:
            return _normalize_multistate_subject(ms_hits[0])

    # 2. Maryland SDAT / iMAP
    md_hits = search_maryland_property(q)
    if md_hits:
        return _normalize_maryland_subject(md_hits[0])

    # 3. Fallback to Multi-State if MD found nothing
    if not is_non_md:
        ms_hits = search_parcel_intelligent(q)
        if ms_hits:
            return _normalize_multistate_subject(ms_hits[0])

    # 4. Universal 50-State / 3,143-County Nationwide Geocoder + Live Statewide GIS fallback
    nw_hits = search_nationwide_property(q)
    if nw_hits:
        return _normalize_multistate_subject(nw_hits[0])

    return None


def _normalize_maryland_subject(prop: Dict[str, Any]) -> Dict[str, Any]:
    val = prop.get("valuation") or {}
    dims = prop.get("dimensions") or {}
    zoning = prop.get("zoning") or {}
    legal = prop.get("legal") or {}
    trans = prop.get("transfer_history") or {}
    coords = prop.get("coordinates") or {}

    lat = float(coords.get("lat") or 0.0)
    lon = float(coords.get("lon") or 0.0)
    acres = float(dims.get("acres") or 0.0)
    land_val = float(val.get("land_value") or 0.0)
    imp_val = float(val.get("improvement_value") or 0.0)
    tot_val = float(val.get("total_value") or 0.0)

    w = dims.get("width")
    d = dims.get("depth")
    dims_str = f"{w} ft x {d} ft" if (w and d) else (f"{acres:.2f} acres" if acres > 0 else "See Plat")
    min_side = min(float(w), float(d)) if (w and d and str(w).replace(".", "").isdigit() and str(d).replace(".", "").isdigit()) else 999.0

    addr = str(prop.get("address") or "Vacant Parcel").strip()
    city = str(prop.get("city") or "").strip()
    zipcode = str(prop.get("zipcode") or "").strip()
    jurs = str(prop.get("jurisdiction") or "MD").strip()

    fema = _fetch_fema_zone(lat, lon)
    wetland = _fetch_nwi_wetland(lat, lon)

    om = prop.get("owner_mailing") or {}
    mail_parts = [p for p in [om.get("line1"), om.get("line2"), om.get("city"), f"{om.get('state') or ''} {om.get('zip') or ''}".strip()] if p and str(p).strip() not in ("None", "0")]
    mailing_str = ", ".join(str(p).strip() for p in mail_parts) or "See MD SDAT"
    is_absentee = bool(om.get("is_absentee", False))

    owner_of_rec = ""
    md_tax_flag = False
    try:
        tx = inspect_property_tax_status(prop)
        owner_of_rec = str(tx.get("owner_of_record") or "").strip()
        md_tax_flag = bool(tx.get("tax_sale_flag", False))
    except Exception:
        pass
    if not owner_of_rec or owner_of_rec in ("N/A", "None"):
        owner_of_rec = str(om.get("line1") or "See MD SDAT").strip()

    return {
        "state": "MD",
        "county": jurs,
        "apn": str(prop.get("account_id") or "N/A"),
        "address": addr,
        "city": city,
        "zip": zipcode,
        "full_location": ", ".join([p for p in [addr, city, f"MD {zipcode}".strip()] if p]),
        "subdivision": str(legal.get("subdivision") or "").strip(),
        "legal": " ".join([str(legal.get(k) or "").strip() for k in ("legal1", "legal2", "legal3") if legal.get(k)]).strip() or "See MD SDAT",
        "zoning": f"{zoning.get('code') or 'N/A'} ({zoning.get('land_use_desc') or 'Land'})",
        "is_vacant": (imp_val <= 1000),
        "acres": round(acres, 3),
        "dims_ft": dims_str,
        "min_side_ft": min_side,
        "land_val": land_val,
        "imp_val": imp_val,
        "county_val": tot_val,
        "last_sale_price": float(trans.get("consideration_price") or 0.0),
        "last_sale_date": str(trans.get("transfer_date") or "N/A"),
        "deed_book": str(trans.get("deed_liber") or "").strip(),
        "deed_page": str(trans.get("deed_folio") or "").strip(),
        "prior_deed_book": str(trans.get("prior_liber") or "").strip(),
        "prior_deed_page": str(trans.get("prior_folio") or "").strip(),
        "deed_type": str(trans.get("deed_type") or "").strip(),
        "tax_sale_flag": md_tax_flag,
        "owner": owner_of_rec,
        "mailing_address": mailing_str,
        "is_absentee": is_absentee,
        "lat": lat,
        "lon": lon,
        "fema": fema,
        "wetland": wetland,
        "nbhd": "",
        "risk_flags": [],
        "collector_phone": "MD SDAT / County Treasury",
        "assessor_url": prop.get("sdat_web_url") or "",
        "raw_source": "MD iMAP / SDAT Statewide GIS",
    }


def _normalize_multistate_subject(d: Dict[str, Any]) -> Dict[str, Any]:
    state = str(d.get("state") or "CO").upper()
    county = str(d.get("county") or "Unknown").strip()
    apn = str(d.get("parcel") or d.get("state_parcel_id") or "N/A").strip()
    lat = float(d.get("lat") or 0.0)
    lon = float(d.get("lon") or 0.0)
    acres = float(d.get("acres") or 0.0)
    land_val = float(d.get("land_val") or 0.0)
    imp_val = float(d.get("imp_val") or 0.0)
    tot_val = float(d.get("actual_val") or d.get("total_actual_val") or (land_val + imp_val) or 0.0)

    fema = str(d.get("fema") or "")
    if not fema or fema == "Zone X (Unchecked)":
        fema = _fetch_fema_zone(lat, lon)
    wetland = str(d.get("wetland") or "")
    if not wetland:
        wetland = _fetch_nwi_wetland(lat, lon)

    situs = str(d.get("situs_address") or d.get("address") or f"{county} County, {state}").strip()
    city = str(d.get("city") or "").strip()
    zipcode = str(d.get("zip") or "").strip()

    return {
        "state": state,
        "county": county,
        "apn": apn,
        "address": str(d.get("addr_raw") or situs),
        "city": city or county,
        "zip": zipcode,
        "full_location": situs,
        "subdivision": str(d.get("subdivision") or d.get("subd") or "").strip(),
        "legal": str(d.get("legal") or "See County Assessor").strip(),
        "zoning": str(d.get("prop_type") or "Residential / Land").strip(),
        "is_vacant": (imp_val <= 1000),
        "acres": round(acres, 3),
        "dims_ft": str(d.get("dims_ft") or (f"{acres:.2f} acres" if acres > 0 else "See County Plat")),
        "min_side_ft": float(d.get("min_side_ft") or 999.0),
        "land_val": land_val,
        "imp_val": imp_val,
        "county_val": tot_val,
        "last_sale_price": float(d.get("sale_price") or 0.0),
        "last_sale_date": str(d.get("sale_date") or "N/A"),
        "deed_book": str(d.get("deed_book") or "").strip(),
        "deed_page": str(d.get("deed_page") or "").strip(),
        "deed_type": str(d.get("deed_type") or "").strip(),
        "tax_sale_flag": bool(d.get("tax_sale_flag") or d.get("sale_no") or float(d.get("face_amount") or 0) > 0),
        "face_amount": float(d.get("face_amount") or 0.0),
        "total_billed": float(d.get("total_billed") or 0.0),
        "treasurer_url": str(d.get("treasurer_link") or ""),
        "owner": str(d.get("owner") or d.get("owners_tyler") or "N/A"),
        "mailing_address": str(d.get("mailing_address") or "Check County Assessor / Tax Bill"),
        "is_absentee": bool(d.get("mailing_address") and state not in str(d.get("mailing_address")).upper()),
        "lat": lat,
        "lon": lon,
        "fema": fema,
        "wetland": wetland,
        "nbhd": str(d.get("nbhd") or ""),
        "risk_flags": list(d.get("risk_flags") or []),
        "collector_phone": str(d.get("collector_phone") or "County Treasurer/Collector"),
        "assessor_url": str(d.get("assessor_link") or ""),
        "raw_source": str(d.get("data_source") or f"{county} County, {state} Live GIS"),
    }


def _fetch_md_radius_comps(subj: Dict[str, Any]) -> Dict[str, Any]:
    """
    Pull REAL recorded deed sales (CONSIDR1 & TRADATE) + vacant assessed land comps +
    nearby developed homes within 1.5–3.0 miles via free official Maryland iMAP GIS!
    """
    lat, lon = subj["lat"], subj["lon"]
    if not (lat and lon):
        return {"sold_comps": [], "assessed_comps": [], "nearby_homes": [], "radius_miles": 0.0, "source": "MD iMAP"}

    subj_ac = subj["acres"] if subj["acres"] > 0 else 0.5
    min_ac = max(0.05, subj_ac * 0.25)
    max_ac = max(2.0, subj_ac * 3.0)
    self_apn = subj["apn"]
    vacant_only = subj["is_vacant"]

    sold_comps: List[Dict[str, Any]] = []
    assessed_comps: List[Dict[str, Any]] = []
    nearby_homes: List[Dict[str, Any]] = []
    used_radius_mi = 1.5

    # Try 1.5 mi first, expand to 3.0 mi if < 4 sold comps
    for rad_m, rad_mi in [(2414, 1.5), (4828, 3.0)]:
        used_radius_mi = rad_mi
        where_sold = (
            f"CONSIDR1 >= 2500 AND ACRES >= {min_ac:.3f} AND ACRES <= {max_ac:.3f}"
            + (" AND (NFMIMPVL = 0 OR NFMIMPVL IS NULL)" if vacant_only else " AND NFMIMPVL > 0")
        )
        try:
            r = requests.get(
                MD_PROPERTY_DATA_URL,
                params={
                    "geometry": f"{lon},{lat}",
                    "geometryType": "esriGeometryPoint",
                    "inSR": "4326",
                    "distance": rad_m,
                    "units": "esriSRUnit_Meter",
                    "spatialRel": "esriSpatialRelIntersects",
                    "where": where_sold,
                    "outFields": "ACCTID,ADDRESS,CITY,ACRES,ZONING,NFMLNDVL,NFMIMPVL,NFMTTLVL,CONSIDR1,TRADATE,DESCSUBD",
                    "orderByFields": "TRADATE DESC",
                    "returnGeometry": "true",
                    "resultRecordCount": "25",
                    "f": "json",
                },
                timeout=12,
            ).json()
            feats = r.get("features", [])
            seen = set()
            sold_comps = []
            for f in feats:
                a = f.get("attributes") or {}
                cid = str(a.get("ACCTID") or "")
                if not cid or cid == self_apn or cid in seen:
                    continue
                seen.add(cid)
                price = float(a.get("CONSIDR1") or 0.0)
                tdate = format_date_str(a.get("TRADATE"))
                ac = float(a.get("ACRES") or 0.0)
                # Keep sales from 2020 onward so comps reflect current market cycle
                if tdate != "N/A" and len(tdate) >= 4 and tdate[:4].isdigit() and int(tdate[:4]) < 2020:
                    continue
                geom = f.get("geometry") or {}
                clat, clon = web_mercator_to_latlon(geom.get("x", 0), geom.get("y", 0)) if geom.get("x") else (0.0, 0.0)
                dist = _haversine_miles(lat, lon, clat, clon) if clat else rad_mi
                sold_comps.append({
                    "apn": cid,
                    "address": (a.get("ADDRESS") or a.get("DESCSUBD") or "Vacant Lot").strip(),
                    "city": (a.get("CITY") or subj["city"]).strip(),
                    "acres": round(ac, 3),
                    "price": price,
                    "price_per_acre": round(price / ac, 0) if ac > 0 else 0.0,
                    "sale_date": tdate,
                    "county_val": float(a.get("NFMTTLVL") or 0.0),
                    "zoning": str(a.get("ZONING") or "N/A"),
                    "distance_mi": dist,
                    "comp_type": "Recorded Deed Sale",
                })
            if len(sold_comps) >= 4:
                break
        except Exception:
            continue

    # Sort by recency + proximity, cap top 8
    sold_comps.sort(key=lambda x: (x["sale_date"] or "0000", -x["distance_mi"]), reverse=True)

    # Pull nearby developed homes within 0.5 mi (800m) for neighborhood ARV context
    try:
        rh = requests.get(
            MD_PROPERTY_DATA_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "distance": 800,
                "units": "esriSRUnit_Meter",
                "spatialRel": "esriSpatialRelIntersects",
                "where": "NFMIMPVL > 25000",
                "outFields": "ACCTID,ADDRESS,ACRES,NFMLNDVL,NFMIMPVL,NFMTTLVL,CONSIDR1,TRADATE",
                "returnGeometry": "false",
                "resultRecordCount": "12",
                "f": "json",
            },
            timeout=10,
        ).json()
        for f in rh.get("features", [])[:8]:
            a = f.get("attributes") or {}
            if str(a.get("ACCTID") or "") == self_apn:
                continue
            nearby_homes.append({
                "apn": str(a.get("ACCTID") or ""),
                "address": (a.get("ADDRESS") or "Nearby Home").strip(),
                "acres": round(float(a.get("ACRES") or 0.0), 2),
                "total_val": float(a.get("NFMTTLVL") or 0.0),
                "sale_price": float(a.get("CONSIDR1") or 0.0),
                "sale_date": format_date_str(a.get("TRADATE")),
            })
    except Exception:
        pass

    return {
        "sold_comps": sold_comps[:8],
        "assessed_comps": assessed_comps[:8],
        "nearby_homes": nearby_homes[:6],
        "radius_miles": used_radius_mi,
        "source": "MD iMAP / SDAT Live Recorded Deeds",
    }


def _fetch_ar_radius_comps(subj: Dict[str, Any]) -> Dict[str, Any]:
    """
    Pull live surrounding vacant-land assessor comps AND developed home comps within 0.25–0.75 mi
    via free official Arkansas GIS Office Statewide Parcels API!
    """
    lat, lon = subj["lat"], subj["lon"]
    if not (lat and lon):
        return {"sold_comps": [], "assessed_comps": [], "nearby_homes": [], "radius_miles": 0.0, "source": "Arkansas GIS"}

    self_apn = subj["apn"]
    assessed_comps: List[Dict[str, Any]] = []
    nearby_homes: List[Dict[str, Any]] = []
    used_mi = 0.35

    for rad_m, rad_mi in [(560, 0.35), (1200, 0.75)]:
        used_mi = rad_mi
        try:
            r = requests.get(
                AR_GIS_PARCELS_URL,
                params={
                    "geometry": f"{lon},{lat}",
                    "geometryType": "esriGeometryPoint",
                    "inSR": "4326",
                    "distance": rad_m,
                    "units": "esriSRUnit_Meter",
                    "spatialRel": "esriSpatialRelIntersects",
                    "outFields": "parcelid,adrlabel,adrcity,subdivision,landvalue,impvalue,totalvalue,taxarea,Shape__Area,ownername",
                    "returnGeometry": "true",
                    "resultRecordCount": "40",
                    "f": "json",
                },
                timeout=12,
            ).json()
            feats = r.get("features", [])
            assessed_comps = []
            nearby_homes = []
            for f in feats:
                a = f.get("attributes") or {}
                cid = str(a.get("parcelid") or "")
                if not cid or cid == self_apn:
                    continue
                tot = float(a.get("totalvalue") or 0.0)
                lnd = float(a.get("landvalue") or 0.0)
                imp = float(a.get("impvalue") or 0.0)
                ac = float(a.get("taxarea") or 0.0)
                if ac <= 0:
                    ac = round(float(a.get("Shape__Area") or 0.0) / 4046.86, 3)
                rings = (f.get("geometry") or {}).get("rings") or []
                clat = clon = 0.0
                if rings and rings[0]:
                    clat = sum(p[1] for p in rings[0]) / len(rings[0])
                    clon = sum(p[0] for p in rings[0]) / len(rings[0])
                dist = _haversine_miles(lat, lon, clat, clon) if clat else rad_mi
                addr = (a.get("adrlabel") or a.get("subdivision") or "Vacant Lot").strip()
                if addr in ("0", ""):
                    addr = (a.get("subdivision") or f"{subj['county']} Vacant Lot").strip()
                if imp > 500:
                    nearby_homes.append({
                        "apn": cid,
                        "address": addr,
                        "acres": round(ac, 3),
                        "total_val": tot,
                        "sale_price": 0.0,
                        "sale_date": "Assessed",
                        "distance_mi": dist,
                    })
                elif tot > 0:
                    assessed_comps.append({
                        "apn": cid,
                        "address": addr,
                        "city": (a.get("adrcity") or subj["city"]).strip(),
                        "acres": round(ac, 3),
                        "price": lnd if lnd > 0 else tot,
                        "price_per_acre": round((lnd if lnd > 0 else tot) / ac, 0) if ac > 0 else 0.0,
                        "sale_date": "2026 Roll",
                        "county_val": tot,
                        "zoning": "Vacant Res",
                        "distance_mi": dist,
                        "comp_type": "County Market Value Comp",
                    })
            if len(assessed_comps) >= 5:
                break
        except Exception:
            continue

    assessed_comps.sort(key=lambda x: x["distance_mi"])
    nearby_homes.sort(key=lambda x: -x["total_val"])

    return {
        "sold_comps": [],
        "assessed_comps": assessed_comps[:8],
        "nearby_homes": nearby_homes[:6],
        "radius_miles": used_mi,
        "source": "Arkansas Statewide GIS Live Parcel Roll",
    }


def _fetch_realie_comps_optional(subj: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Optional plug-and-play nationwide recorded deed comps via Realie.ai when REALIE_API_KEY is set.
    Zero cost if key is not configured.
    """
    api_key = os.environ.get("REALIE_API_KEY", "").strip()
    if not api_key or not (subj["lat"] and subj["lon"]):
        return []
    try:
        r = requests.get(
            "https://app.realie.ai/api/public/premium/comparables",
            headers={"Authorization": api_key},
            params={
                "latitude": subj["lat"],
                "longitude": subj["lon"],
                "radius": 2.0,
                "timeFrame": 18,
                "maxResults": 10,
            },
            timeout=10,
        )
        if r.status_code != 200:
            return []
        payload = r.json()
        items = payload.get("comparables") or payload.get("data") or []
        out = []
        for it in items:
            price = float(it.get("transferPrice") or it.get("salePrice") or 0.0)
            if price < 1000:
                continue
            ac = float(it.get("acres") or (float(it.get("lotSize") or 0) / 43560.0) or 0.0)
            out.append({
                "apn": str(it.get("parcelId") or it.get("apn") or "N/A"),
                "address": str(it.get("address") or "Recorded Sale").strip(),
                "city": str(it.get("city") or subj["city"]).strip(),
                "acres": round(ac, 3),
                "price": price,
                "price_per_acre": round(price / ac, 0) if ac > 0 else 0.0,
                "sale_date": str(it.get("transferDate") or it.get("saleDate") or "N/A")[:10],
                "county_val": float(it.get("totalMarketValue") or 0.0),
                "zoning": str(it.get("zoning") or "N/A"),
                "distance_mi": round(float(it.get("distance") or 0.0), 2),
                "comp_type": "Realie Recorded Deed Sale",
            })
        return out
    except Exception:
        return []


def compute_valuation_and_offers(subj: Dict[str, Any], comp_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """
    Core Land Investor Pricing Engine:
      1. Derives baseline retail value from recorded sold comps (primary) or assessed land comps + subject county value.
      2. Applies transparent physical/legal risk haircuts (FEMA Zone A/AE, Wetlands, Narrow Sliver, High POA Trap).
      3. Outputs Seller Cash Offers (Opening & MAO), Auction Max Bid Ceiling, and Buyer Disposition Pricing
         (Wholesale Cash, Assignment vs. Double Close rule @ $20k spread, Retail List, and Owner-Finance CFD).
    """
    sold = comp_bundle.get("sold_comps") or []
    assessed = comp_bundle.get("assessed_comps") or []
    homes = comp_bundle.get("nearby_homes") or []

    subj_ac = subj["acres"] if subj["acres"] > 0 else 0.0
    county_val = float(subj["county_val"] or 0.0)

    # 1. Baseline Unadjusted Retail Estimate
    basis_method = "Subject County Market Value"
    comp_median = 0.0
    comp_ppa = 0.0

    if sold:
        prices = [c["price"] for c in sold if c["price"] > 0]
        ppas = [c["price_per_acre"] for c in sold if c["price_per_acre"] > 0]
        comp_median = statistics.median(prices) if prices else 0.0
        comp_ppa = statistics.median(ppas) if ppas else 0.0
        if subj_ac > 0 and comp_ppa > 0:
            ac_implied = comp_ppa * subj_ac
            # Blend acreage-implied & median lot price so odd-size lots don't blow up
            base_retail = 0.55 * comp_median + 0.45 * min(ac_implied, comp_median * 2.2)
        else:
            base_retail = comp_median
        if county_val > 0:
            # Anchor lightly with county value (15%) to dampen outlier sales
            base_retail = 0.85 * base_retail + 0.15 * county_val
        basis_method = f"Live Recorded Deed Comps ({len(sold)} sales within {comp_bundle.get('radius_miles', 1.5)} mi)"
    elif assessed:
        prices = [c["price"] for c in assessed if c["price"] > 0]
        ppas = [c["price_per_acre"] for c in assessed if c["price_per_acre"] > 0]
        comp_median = statistics.median(prices) if prices else 0.0
        comp_ppa = statistics.median(ppas) if ppas else 0.0
        # County assessed vacant land values in AR/CO/MN often track ~85-100% of conservative retail
        if county_val > 0 and comp_median > 0:
            base_retail = 0.55 * county_val + 0.45 * comp_median
        else:
            base_retail = county_val or comp_median
        basis_method = f"Surrounding County Market Comps ({len(assessed)} parcels within {comp_bundle.get('radius_miles', 0.5)} mi)"
    else:
        base_retail = county_val
        basis_method = "County Assessor Market Valuation (Verify on Zillow/Redfin)"

    # 2. Risk & Physical Adjustments
    adjustments: List[Dict[str, Any]] = []
    multiplier = 1.0

    fema = str(subj.get("fema") or "")
    wetland = str(subj.get("wetland") or "None")
    min_side = float(subj.get("min_side_ft") or 999.0)
    legal_u = str(subj.get("legal") or "").upper()
    nbhd_u = str(subj.get("nbhd") or "").upper()
    city_u = str(subj.get("city") or "").upper()

    is_sliver = (
        (0 < min_side < 35)
        or (0 < subj_ac < 0.08 and subj["is_vacant"])
        or bool(re.search(r"\b(STRIP|ALLEY|EASEMENT|22'\s*N&S|10'\s*OFF|15'\s*OFF)\b", legal_u))
    )
    if is_sliver:
        adjustments.append({"factor": "Narrow / Unbuildable Sliver (<35 ft)", "pct": -70})
        multiplier *= 0.30

    if "SFHA=T" in fema or re.search(r"\b(AE|AH|AO|VE|A)\s*\(SFHA=T\)", fema):
        adjustments.append({"factor": f"FEMA Floodplain ({fema})", "pct": -40})
        multiplier *= 0.60

    if wetland not in ("None", "None (Verify)", ""):
        adjustments.append({"factor": f"USFWS Wetland ({wetland})", "pct": -35})
        multiplier *= 0.65

    if nbhd_u.startswith("FFBAY") or "FAIRFIELD BAY" in city_u:
        adjustments.append({"factor": "High Mandatory POA Dues ($576-$696/yr)", "pct": -45})
        multiplier *= 0.55

    if subj["is_vacant"] and len(homes) >= 4 and not is_sliver:
        adjustments.append({"factor": f"Active Built Neighborhood ({len(homes)} nearby homes)", "pct": +10})
        multiplier *= 1.10

    erv = round(max(0.0, base_retail * multiplier), -1)  # nearest $10
    erv_low = round(erv * 0.85, -1)
    erv_high = round(erv * 1.15, -1)

    # 3. Seller Offer Matrix (Land Closers Blueprint / Elevate & Cash-Flip Math)
    if is_sliver or erv < 1200:
        seller_open = 0.0
        seller_mao = 0.0
        auction_max_bid = 0.0
        buyer_wholesale = round(erv * 0.70, -1)
        buyer_retail = erv
        exit_strategy = "PASS / AVOID — Too small or low-value after closing & title costs"
        deal_grade = "Grade D (Avoid)"
    else:
        # Cash Flip Opening (35% ERV) & MAO (45% ERV, or Elevate spread rule on >=$25k retail)
        if erv >= 25000:
            # Builder / Elevate Wholesale Math: ensure >= $10k-$20k spread after ~$3k closing
            buyer_wholesale = round(erv * 0.72, -2)
            target_spread = 15000.0 if erv >= 45000 else 10000.0
            seller_mao = max(round(erv * 0.45, -2), round(buyer_wholesale - target_spread - 2500.0, -2))
            seller_mao = min(seller_mao, round(erv * 0.58, -2))
            seller_open = round(seller_mao * 0.82, -2)
            auction_max_bid = max(0.0, round(erv * 0.35 - 3500.0, -2))
        else:
            # Sub-$25k rural/recreational/infill lots
            buyer_wholesale = round(erv * 0.70, -1)
            seller_mao = max(0.0, round(erv * 0.40, -1))
            seller_open = max(0.0, round(erv * 0.30, -1))
            auction_max_bid = max(0.0, round(erv * 0.28, -1))

        buyer_retail = round(erv * 0.95, -1)
        est_spread = max(0.0, buyer_wholesale - seller_mao)
        if est_spread > 20000:
            exit_strategy = "DOUBLE CLOSE (Spread > $20,000 Elevate Rule) — Wholesale to Cash Builder/Buyer"
        elif erv >= 15000:
            exit_strategy = "ASSIGNMENT CONTRACT (Spread <= $20k) or Cash Resale w/ Title Insurance"
        else:
            exit_strategy = "CASH QUITCLAIM FLIP or Owner-Financed Contract for Deed (Avoid $3k Quiet Title)"

        if erv >= 25000 and multiplier >= 0.95:
            deal_grade = "Grade A (Prime Flip / Wholesale)"
        elif erv >= 5000 and multiplier >= 0.85:
            deal_grade = "Grade B (Solid Spread)"
        else:
            deal_grade = "Grade C (Thin Margin / Discount Only)"

    # Owner Financing / CFD Offer Option (Great for Buyer Brief!)
    cfd_price = round(erv * 1.10, -1)
    cfd_down = round(max(250.0, cfd_price * 0.15), -1)
    cfd_fin = max(0.0, cfd_price - cfd_down)
    term_mos = 48 if cfd_price >= 10000 else 24
    r_mo = 0.099 / 12.0
    cfd_pmt = round((cfd_fin * (r_mo * (1 + r_mo) ** term_mos) / ((1 + r_mo) ** term_mos - 1)), 0) if cfd_fin > 0 else 0.0

    return {
        "basis_method": basis_method,
        "comp_median": round(comp_median, 0),
        "comp_ppa": round(comp_ppa, 0),
        "adjustments": adjustments,
        "net_adjustment_pct": round((multiplier - 1.0) * 100, 1),
        "erv": erv,
        "erv_low": erv_low,
        "erv_high": erv_high,
        "seller_opening_offer": seller_open,
        "seller_mao": seller_mao,
        "auction_max_bid": auction_max_bid,
        "buyer_wholesale_price": buyer_wholesale,
        "buyer_retail_price": buyer_retail,
        "est_wholesale_spread": max(0.0, round(buyer_wholesale - seller_mao, 0)),
        "exit_strategy": exit_strategy,
        "deal_grade": deal_grade,
        "cfd_price": cfd_price,
        "cfd_down": cfd_down,
        "cfd_monthly": cfd_pmt,
        "cfd_months": term_mos,
    }


def generate_comp_report(raw_query: str, allow_paid_api: bool = False) -> Optional[Dict[str, Any]]:
    """Master entry point: resolve parcel, pull free live GIS comps (+ optional paid APIs ONLY when allow_paid_api=True), score & price."""
    subj = _resolve_subject_parcel(raw_query)
    if not subj:
        return None

    state = subj["state"]
    if state == "MD":
        comp_bundle = _fetch_md_radius_comps(subj)
    elif state == "AR":
        comp_bundle = _fetch_ar_radius_comps(subj)
    elif state in ("NC", "WI", "NJ", "MN", "CT"):
        comp_bundle = fetch_statewide_gis_comps(subj)
    else:
        comp_bundle = {
            "sold_comps": [],
            "assessed_comps": [],
            "nearby_homes": [],
            "radius_miles": 1.0,
            "source": subj.get("raw_source") or f"{subj['county']} County, {state} Live GIS",
        }

    # Optional nationwide Realie.ai deed comps ONLY when authorized (allow_paid_api=True)
    realie_comps = _fetch_realie_comps_optional(subj) if allow_paid_api else []
    if realie_comps:
        comp_bundle["sold_comps"] = realie_comps + comp_bundle.get("sold_comps", [])
        comp_bundle["source"] += " + Realie.ai Nationwide Deeds"

    pricing = compute_valuation_and_offers(subj, comp_bundle)
    regime_guidance = build_regime_decision_guidance(
        state,
        county_val=float(subj.get("county_val") or 0.0),
        fema=str(subj.get("fema") or ""),
        wetland=str(subj.get("wetland") or ""),
    )
    ext_links = _build_external_comp_links(subj["city"], subj["state"], subj["zip"], subj["lat"], subj["lon"])
    contact_intel = get_owner_contact_intel(
        owner_name=subj.get("owner", ""),
        apn=subj.get("apn", ""),
        county=subj.get("county", ""),
        state=subj.get("state", ""),
        address=subj.get("address", ""),
        city=subj.get("city", ""),
        zipcode=subj.get("zip", ""),
        mailing_address=subj.get("mailing_address", ""),
        is_absentee=bool(subj.get("is_absentee", False)),
        offer_amount=float(pricing.get("seller_opening_offer") or 0.0),
        allow_paid_api=allow_paid_api,
    )
    title_screen = analyze_nationwide_title(subj)

    apn_clean = str(subj.get("apn") or "").strip()
    apn_usable = bool(apn_clean and apn_clean not in ("N/A", "See County CAD/Assessor"))
    if state in ("MD", "AR", "IL", "CO") and apn_usable:
        q_token = apn_clean if (state in ("MD", "AR") or re.search(r"\d", apn_clean)) else raw_query.strip()
    else:
        # Preserve full address / state token for all other states so share links always resolve unambiguously
        q_token = raw_query.strip()
    q_param = urllib.parse.quote(q_token, safe="")

    base_url = get_public_base_url()
    share_links = {
        "investor_url": f"{base_url}/comp?q={q_param}",
        "buyer_url": f"{base_url}/comp?q={q_param}&view=buyer",
        "seller_url": f"{base_url}/comp?q={q_param}&view=seller",
        "api_url": f"{base_url}/api/comp?q={q_param}",
    }

    return {
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "query": raw_query,
        "subject": subj,
        "comps": comp_bundle,
        "pricing": pricing,
        "regime": regime_guidance,
        "contact": contact_intel,
        "title_screen": title_screen,
        "external_links": ext_links,
        "share_links": share_links,
    }


def format_comp_telegram_html(report: Dict[str, Any]) -> str:
    """Render a crisp Telegram HTML Deal Desk Comp & Offer Card with 3 shareable links."""
    esc = html.escape
    s = report["subject"]
    c = report["comps"]
    p = report["pricing"]
    links = report["share_links"]
    ext = report["external_links"]

    badge = "🟢" if "Grade A" in p["deal_grade"] else ("🟡" if "Grade B" in p["deal_grade"] else ("🟠" if "Grade C" in p["deal_grade"] else "🔴"))
    sold = c.get("sold_comps") or []
    assessed = c.get("assessed_comps") or []
    homes = c.get("nearby_homes") or []
    active_list = sold if sold else assessed

    lines = [
        f"📊 <b>COMP &amp; OFFER REPORT — {esc(s['county'].upper())}, {esc(s['state'])}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>Subject:</b> <code>{esc(s['full_location'])}</code>",
        f"🏷️ <b>APN:</b> <code>{esc(s['apn'])}</code> | <b>Size:</b> <b>{s['acres']:.3f} ac</b> ({esc(s['dims_ft'])})",
        f"{badge} <b>Deal Grade:</b> <b>{esc(p['deal_grade'])}</b>",
        f"🛰️ <b>FEMA:</b> <code>{esc(s['fema'])}</code> | <b>Wetland:</b> <code>{esc(s['wetland'])}</code>",
        "",
        "🏦 <b>VALUATION &amp; MARKET COMPS:</b>",
        f"• <b>Method:</b> {esc(p['basis_method'])}",
        f"• <b>County Assessor Value:</b> <b>${s['county_val']:,.0f}</b> (Land ${s['land_val']:,.0f} | Imp ${s['imp_val']:,.0f})",
    ]
    if p["comp_median"] > 0:
        ppa_str = f" (~${p['comp_ppa']:,.0f}/ac)" if p["comp_ppa"] > 0 else ""
        lines.append(f"• <b>Nearby Comp Median:</b> <b>${p['comp_median']:,.0f}</b>{ppa_str} ({len(active_list)} comps)")
    if homes:
        home_med = statistics.median([h["total_val"] for h in homes if h["total_val"] > 0] or [0])
        lines.append(f"• <b>Nearby Built Homes:</b> <b>{len(homes)} homes</b> (Median Val: <b>${home_med:,.0f}</b>)")
    if p["adjustments"]:
        adj_txt = ", ".join(f"{a['factor']} ({a['pct']:+d}%)" for a in p["adjustments"])
        lines.append(f"• <b>Adjustments ({p['net_adjustment_pct']:+.1f}%):</b> <i>{esc(adj_txt)}</i>")

    lines.extend([
        f"• <b>Est. Retail Value (ERV):</b> <b>${p['erv']:,.0f}</b> (Range: ${p['erv_low']:,.0f} – ${p['erv_high']:,.0f})",
        "",
        "🎯 <b>SELLER OFFER &amp; BUYER PRICING MATRIX:</b>",
        f"• 📩 <b>Seller Opening Offer:</b> <b>${p['seller_opening_offer']:,.0f}</b>",
        f"• 🛑 <b>Seller Max Allowable Offer (MAO):</b> <b>${p['seller_mao']:,.0f}</b>",
        f"• 🔨 <b>Tax Auction Max Bid Ceiling:</b> <b>${p['auction_max_bid']:,.0f}</b>",
        f"• 🤝 <b>Buyer Wholesale Cash Price:</b> <b>${p['buyer_wholesale_price']:,.0f}</b> (Est. Spread: <b>${p['est_wholesale_spread']:,.0f}</b>)",
        f"• 🏷️ <b>Retail List / Owner-Finance:</b> <b>${p['buyer_retail_price']:,.0f}</b> cash | <b>${p['cfd_price']:,.0f}</b> CFD (${p['cfd_down']:,.0f} dn, ${p['cfd_monthly']:,.0f}/mo × {p['cfd_months']}m)",
        f"• 🧭 <b>Exit Strategy:</b> <i>{esc(p['exit_strategy'])}</i>",
    ])

    if active_list:
        lines.append("")
        lines.append(f"🏘️ <b>TOP {min(4, len(active_list))} NEARBY COMPS:</b>")
        for idx, cp in enumerate(active_list[:4], 1):
            lines.append(
                f"{idx}. <code>{esc(cp['address'][:28])}</code> — <b>${cp['price']:,.0f}</b> "
                f"({cp['acres']:.2f} ac | {cp['distance_mi']:.2f} mi | {esc(cp['sale_date'])})"
            )

    reg = report.get("regime")
    if reg:
        lines.extend([
            "",
            f"{reg.get('regime_emoji', '⚖️')} <b>STATE TAX SALE REGIME — {esc(reg.get('state_name', s['state']).upper())} ({esc(reg.get('regime_label', ''))}):</b>",
            f"• <b>Rate/Penalty:</b> <b>{esc(reg.get('statutory_rate', 'N/A'))}</b> | <b>Redemption:</b> <b>{esc(reg.get('redemption_period', 'N/A'))}</b>",
            f"• <b>Disclosure:</b> {esc(reg.get('disclosure_label', ''))}",
        ])
        for rb in (reg.get("bullets") or [])[:2]:
            lines.append(f"• <i>{esc(rb)}</i>")

    contact = report.get("contact")
    if contact:
        lines.append("")
        lines.append(format_contact_section_telegram_html(contact))

    ts = report.get("title_screen")
    if ts:
        q_hint = str(report.get("query") or s.get("apn") or "").strip()
        lines.append("")
        lines.append(format_compact_checklist_telegram_html(ts, q_hint=q_hint))

    lines.extend([
        "",
        "🔗 <b>SHAREABLE LIVE COMP REPORT LINKS:</b>",
        f"• 📊 <a href=\"{esc(links['investor_url'])}\">Open Full Investor Deal Desk Report</a>",
        f"• 🤝 <a href=\"{esc(links['buyer_url'])}\">Shareable BUYER Comp Brief (Hides MAO/Spread)</a>",
        f"• 📩 <a href=\"{esc(links['seller_url'])}\">Shareable SELLER Valuation Brief (Hides Spread)</a>",
        "",
        f"🌐 <a href=\"{esc(ext['zillow_sold'])}\">Zillow Sold Land</a> | <a href=\"{esc(ext['zillow_active'])}\">Zillow Active Land</a>"
        + (f" | <a href=\"{esc(ext['google_maps'])}\">Google Maps Pin</a>" if ext["google_maps"] else ""),
    ])
    return "\n".join(lines)


def render_comp_report_html(report: Dict[str, Any], view: str = "investor") -> str:
    """
    Render a sleek, print-ready, mobile-responsive HTML Comp Report with 3 audience modes:
      - investor: full numbers + 1-click Copy Buyer Link / Copy Seller Link / Print PDF buttons
      - buyer:    clean Landsswap LLC Buyer Disposition Brief (ZERO internal MAO / profit spread shown!)
      - seller:   clean Landsswap LLC Seller Market Valuation & Cash Offer Brief (ZERO resale spread shown!)
    """
    esc = html.escape
    view = (view or "investor").strip().lower()
    if view not in ("investor", "buyer", "seller"):
        view = "investor"

    s = report["subject"]
    c = report["comps"]
    p = report["pricing"]
    links = report["share_links"]
    ext = report["external_links"]

    sold = c.get("sold_comps") or []
    assessed = c.get("assessed_comps") or []
    homes = c.get("nearby_homes") or []
    comp_rows = sold if sold else assessed
    comp_col_label = "Recorded Sale Price" if sold else "County Market Value"

    if view == "buyer":
        page_title = f"{BRAND_NAME} — Property Market & Comp Brief | {s['full_location']}"
        subtitle = f"Prepared by {BRAND_NAME} • Verified County GIS, FEMA Flood &amp; Comparable Market Data • {report['generated_at']}"
        badge_html = "<span class='pill green'>Buyer Market Brief</span>"
    elif view == "seller":
        page_title = f"{BRAND_NAME} — Land Valuation & Cash Offer Brief | {s['full_location']}"
        subtitle = f"Prepared by {BRAND_NAME} • Transparent County Market Data &amp; Cash Offer Summary • {report['generated_at']}"
        badge_html = "<span class='pill blue'>Seller Cash Offer Brief</span>"
    else:
        page_title = f"Investor Comp & Offer Desk — {s['full_location']}"
        subtitle = f"{BRAND_NAME} Internal Underwriting • {esc(s['raw_source'])} • {report['generated_at']}"
        badge_html = f"<span class='pill amber'>{esc(p['deal_grade'])}</span>"

    # Audience-specific Pricing Cards
    if view == "investor":
        pricing_section = f"""
        <div class="card">
          <h2>🎯 Investor Deal Desk — Offer &amp; Exit Pricing Matrix</h2>
          <div class="grid">
            <div class="kv"><div class="k">Est. Retail Value (ERV)</div><div class="v">${p['erv']:,.0f}</div><div class="sub">Range: ${p['erv_low']:,.0f} – ${p['erv_high']:,.0f}</div></div>
            <div class="kv hi-blue"><div class="k">Seller Opening Offer</div><div class="v">${p['seller_opening_offer']:,.0f}</div><div class="sub">Initial anchor offer</div></div>
            <div class="kv hi-amber"><div class="k">Seller Max Offer (MAO)</div><div class="v">${p['seller_mao']:,.0f}</div><div class="sub">Hard contract ceiling</div></div>
            <div class="kv"><div class="k">Tax Auction Max Bid</div><div class="v">${p['auction_max_bid']:,.0f}</div><div class="sub">Net of fees/quiet title</div></div>
            <div class="kv hi-green"><div class="k">Buyer Wholesale Price</div><div class="v">${p['buyer_wholesale_price']:,.0f}</div><div class="sub">Est. Spread: ${p['est_wholesale_spread']:,.0f}</div></div>
            <div class="kv"><div class="k">Retail / Owner-Finance</div><div class="v">${p['buyer_retail_price']:,.0f}</div><div class="sub">CFD: ${p['cfd_price']:,.0f} (${p['cfd_down']:,.0f} dn, ${p['cfd_monthly']:,.0f}/mo)</div></div>
          </div>
          <div class="banner"><strong>Recommended Exit Strategy:</strong> {esc(p['exit_strategy'])}</div>
          <div class="share-bar no-print">
            <button class="btn green" onclick="copyLink('{esc(links['buyer_url'])}', this)">📋 Copy Buyer Share Link</button>
            <button class="btn blue" onclick="copyLink('{esc(links['seller_url'])}', this)">📋 Copy Seller Offer Link</button>
            <a class="btn sec" href="{esc(links['buyer_url'])}" target="_blank">👁 Preview Buyer View</a>
            <a class="btn sec" href="{esc(links['seller_url'])}" target="_blank">👁 Preview Seller View</a>
            <button class="btn sec" onclick="window.print()">🖨 Print / Save PDF</button>
          </div>
        </div>
        """
    elif view == "buyer":
        pricing_section = f"""
        <div class="card">
          <h2>💎 Property Value &amp; Acquisition Options ({esc(BRAND_NAME)})</h2>
          <div class="grid">
            <div class="kv"><div class="k">Est. Retail Market Value</div><div class="v">${p['erv']:,.0f}</div><div class="sub">Market Range: ${p['erv_low']:,.0f} – ${p['erv_high']:,.0f}</div></div>
            <div class="kv hi-green"><div class="k">Discounted Cash Price</div><div class="v">${p['buyer_wholesale_price']:,.0f}</div><div class="sub">Instant equity below retail comps</div></div>
            <div class="kv hi-blue"><div class="k">Owner-Finance Option</div><div class="v">${p['cfd_down']:,.0f} Down</div><div class="sub">${p['cfd_monthly']:,.0f}/mo × {p['cfd_months']} mos (${p['cfd_price']:,.0f} price)</div></div>
            <div class="kv"><div class="k">Closing Method</div><div class="v">Title / Escrow</div><div class="sub">Fast, transparent transfer</div></div>
          </div>
          <div class="banner"><strong>Buyer Highlight:</strong> Verified county parcel data, live FEMA flood &amp; wetland check, and surrounding market comparables below. Ready for quick cash closing or flexible seller financing.</div>
          <div class="share-bar no-print">
            <button class="btn sec" onclick="window.print()">🖨 Print / Save PDF</button>
            {f"<a class='btn blue' href='{esc(ext['google_maps'])}' target='_blank'>📍 View Satellite Map</a>" if ext['google_maps'] else ""}
          </div>
        </div>
        """
    else:
        # Seller-facing transparent valuation & cash offer brief
        pricing_section = f"""
        <div class="card">
          <h2>📩 Cash Purchase Offer &amp; Market Summary ({esc(BRAND_NAME)})</h2>
          <div class="grid">
            <div class="kv"><div class="k">Estimated Retail Range</div><div class="v">${p['erv_low']:,.0f} – ${p['erv_high']:,.0f}</div><div class="sub">As-improved / retail MLS range</div></div>
            <div class="kv hi-green"><div class="k">All-Cash Offer Range</div><div class="v">${p['seller_opening_offer']:,.0f} – ${p['seller_mao']:,.0f}</div><div class="sub">As-is cash purchase — no repairs</div></div>
            <div class="kv"><div class="k">Realtor Commissions</div><div class="v">$0</div><div class="sub">Direct purchase by {esc(BRAND_NAME)}</div></div>
            <div class="kv"><div class="k">Seller Closing Costs</div><div class="v">$0</div><div class="sub">We pay standard title &amp; closing fees</div></div>
          </div>
          <div class="banner"><strong>Why Cash Sellers Choose {esc(BRAND_NAME)}:</strong> Vacant land often sits on the market 6–12+ months with realtor commissions (6–10%), survey/title costs, and ongoing property taxes. Our direct cash offer closes cleanly through a licensed title company or closing attorney with zero out-of-pocket fees to you.</div>
          <div class="share-bar no-print">
            <button class="btn sec" onclick="window.print()">🖨 Print / Save PDF</button>
            {f"<a class='btn blue' href='{esc(ext['google_maps'])}' target='_blank'>📍 View Parcel on Map</a>" if ext['google_maps'] else ""}
          </div>
        </div>
        """

    # Build Adjustments HTML
    adj_html = ""
    if p["adjustments"]:
        items = "".join(
            f"<li><strong>{esc(a['factor'])}:</strong> <span class='{'neg' if a['pct'] < 0 else 'pos'}'>{a['pct']:+d}%</span></li>"
            for a in p["adjustments"]
        )
        adj_html = f"<div class='card'><h2>⚖️ Physical &amp; Market Adjustments ({p['net_adjustment_pct']:+.1f}% Net)</h2><ul class='clean-list'>{items}</ul></div>"

    # Build Comps Table HTML
    if comp_rows:
        rows_html = ""
        for idx, cp in enumerate(comp_rows, 1):
            ppa = f"${cp['price_per_acre']:,.0f}/ac" if cp.get("price_per_acre", 0) > 0 else "—"
            rows_html += (
                f"<tr><td>{idx}</td><td><code>{esc(cp['apn'])}</code></td><td>{esc(cp['address'])}</td>"
                f"<td>{cp['acres']:.3f}</td><td><strong>${cp['price']:,.0f}</strong></td><td>{ppa}</td>"
                f"<td>{cp['distance_mi']:.2f} mi</td><td>{esc(cp['sale_date'])}</td></tr>"
            )
        comps_table = f"""
        <div class="card">
          <h2>🏘️ Comparable Land Parcels ({len(comp_rows)} within {c.get('radius_miles', 1.0)} mi — {esc(c.get('source', 'Live GIS'))})</h2>
          <div class="tbl-wrap">
            <table>
              <thead><tr><th>#</th><th>APN</th><th>Address / Subdivision</th><th>Acres</th><th>{comp_col_label}</th><th>$/Acre</th><th>Distance</th><th>Date / Roll</th></tr></thead>
              <tbody>{rows_html}</tbody>
            </table>
          </div>
        </div>
        """
    else:
        comps_table = f"""
        <div class="card">
          <h2>🏘️ Comparable Land Research Links</h2>
          <p>Live radius sales were limited in this county's open GIS feed. Use the pre-filtered market links below to verify active &amp; sold comps in {esc(s['city'])}, {esc(s['state'])}:</p>
          <a class="btn blue" href="{esc(ext['zillow_sold'])}" target="_blank">Zillow Sold Land</a>
          <a class="btn sec" href="{esc(ext['zillow_active'])}" target="_blank">Zillow Active Land</a>
          <a class="btn sec" href="{esc(ext['redfin_search'])}" target="_blank">Redfin Market</a>
        </div>
        """

    # Build Nearby Homes Context Card
    homes_html = ""
    if homes:
        h_rows = "".join(
            f"<tr><td><code>{esc(h['apn'])}</code></td><td>{esc(h['address'])}</td><td>{h['acres']:.2f} ac</td><td><strong>${h['total_val']:,.0f}</strong></td></tr>"
            for h in homes
        )
        homes_html = f"""
        <div class="card">
          <h2>🏡 Surrounding Developed Homes (Neighborhood Demand &amp; Utility Proof)</h2>
          <div class="tbl-wrap">
            <table>
              <thead><tr><th>APN</th><th>Neighbor Address</th><th>Lot Size</th><th>County Market Value</th></tr></thead>
              <tbody>{h_rows}</tbody>
            </table>
          </div>
        </div>
        """

    # State Statutory Tax Sale Playbook Card — STRICTLY INTERNAL ONLY (view == "investor")!
    regime_html = ""
    reg = report.get("regime")
    if reg and view == "investor":
        rb_items = "".join(f"<li>{esc(b)}</li>" for b in (reg.get("bullets") or []))
        regime_html = f"""
        <div class="card">
          <h2>{reg.get('regime_emoji', '⚖️')} State Tax Sale Regime — {esc(reg.get('state_name', s['state']))} ({esc(reg.get('regime_label', ''))})</h2>
          <div class="grid">
            <div class="kv"><div class="k">Statutory Rate / Penalty</div><div class="v">{esc(reg.get('statutory_rate', 'N/A'))}</div><div class="sub">{esc(reg.get('bidding_method', ''))}</div></div>
            <div class="kv"><div class="k">Redemption Window</div><div class="v">{esc(reg.get('redemption_period', 'N/A'))}</div><div class="sub">{esc(reg.get('disclosure_label', ''))}</div></div>
            <div class="kv"><div class="k">Primary Auction Platforms</div><div class="v" style="font-size:.9rem">{esc(reg.get('platforms', 'County'))}</div><div class="sub">{esc(reg.get('quiet_title', '')[:90])}</div></div>
          </div>
          <ul class="clean-list" style="margin-top:10px;font-size:.88rem;color:#cbd5e1;">{rb_items}</ul>
        </div>
        """

    # Risk Flags & Owner Lead Contact Card — STRICTLY INTERNAL ONLY (view == "investor")!
    # NEVER expose owner personal phones, emails, skip-trace, or internal title checklist on buyer/seller links!
    title_html = render_title_checklist_card_html(report.get("title_screen")) if view == "investor" else ""
    flags_html = ""
    if s.get("risk_flags") and view == "investor":
        fl_items = "".join(f"<li>{esc(f)}</li>" for f in s["risk_flags"])
        flags_html = f"<div class='card warn-card'><h2>⚠️ Automated Underwriting Alerts</h2><ul class='clean-list'>{fl_items}</ul></div>"

    contact_html = ""
    ct = report.get("contact")
    if ct and view == "investor":
        ph_list = ct.get("phones") or []
        em_list = ct.get("emails") or []
        ph_display = (
            "<br>".join(f"<strong>{esc(x['number'])}</strong> ({esc(x['type'])}{' — ⚠️ DNC' if x.get('dnc') else ''})" for x in ph_list)
            if ph_list else (
                "<em>🔒 Paid Skip-Trace Locked to Owner Telegram Chat ($0 billed)</em>"
                if ct.get("paid_api_locked") else (
                    "<em>No match returned ($0 billed)</em>"
                    if ct.get("api_configured") else "<em>Set <code>TRACERFY_API_KEY</code> ($0.02/hit) in Render</em>"
                )
            )
        )
        em_display = (
            "<br>".join(f"<code>{esc(e)}</code>" for e in em_list)
            if em_list else "<em>None returned</em>"
        )
        lk = ct.get("lookup_links") or {}
        lk_btns = []
        label_map = [
            ("sos_registry", "🏛 State SOS Registry"),
            ("opencorporates", "🏢 OpenCorporates"),
            ("google_entity", "🔎 Search LLC Officer"),
            ("truepeoplesearch", "🔎 TruePeopleSearch"),
            ("fastpeoplesearch", "🔎 FastPeopleSearch"),
            ("whitepages", "🔎 Whitepages"),
            ("reverse_mailing_tps", "📬 Reverse Mail Addr (TPS)"),
            ("reverse_mailing_fps", "📬 Reverse Mail Addr (FPS)"),
            ("google_person", "🌐 Google Owner"),
        ]
        for key, lbl in label_map:
            if lk.get(key):
                lk_btns.append(f"<a class='btn sec' href='{esc(lk[key])}' target='_blank' rel='noopener'>{lbl}</a>")
        contact_html = f"""
        <div class="card no-print" style="border-color:#10b981;">
          <h2>📞 Owner &amp; Lead Contact Intelligence (Internal Only — Hidden on Buyer/Seller Links)</h2>
          <div class="grid">
            <div class="kv"><div class="k">Owner of Record</div><div class="v">{esc(ct['owner_clean'])}</div><div class="sub">{esc(ct['entity_type'])}{' • Absentee 🎯' if ct.get('is_absentee') else ''}</div></div>
            <div class="kv"><div class="k">Tax Mailing Address</div><div class="v" style="font-size:.94rem">{esc(ct['mailing_address'])}</div><div class="sub">Direct mail destination</div></div>
            <div class="kv hi-green"><div class="k">Phone Number(s)</div><div class="v" style="font-size:.94rem">{ph_display}</div><div class="sub">{esc(ct['provider'])}</div></div>
            <div class="kv"><div class="k">Email Address(es)</div><div class="v" style="font-size:.92rem">{em_display}</div><div class="sub">Scrub DNC before calling/SMS</div></div>
          </div>
          <div class="banner" style="background:#07281f;border-color:#10b981;">
            <strong>💬 Ready-to-Send Offer SMS / Email Draft:</strong><br>
            <span id="smsDraft" style="font-size:.86rem">{esc(ct['sms_template'])}</span>
            <button class="btn green" style="margin-left:8px;padding:4px 9px;font-size:.78rem" onclick="copyLink(document.getElementById('smsDraft').innerText, this)">📋 Copy Text</button>
          </div>
          <div class="share-bar">{''.join(lk_btns[:6])}</div>
        </div>
        """

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(page_title)}</title>
<style>
  :root {{ --bg:#0f172a; --card:#1e293b; --ink:#e2e8f0; --muted:#94a3b8; --line:#334155; --accent:#38bdf8; --green:#10b981; --amber:#f59e0b; }}
  * {{ box-sizing:border-box; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; background:var(--bg); color:var(--ink); margin:0; padding:18px; line-height:1.5; }}
  .wrap {{ max-width:960px; margin:0 auto; }}
  .hero {{ background:linear-gradient(135deg,#0f294a,#1e3a5f); border:1px solid #3b82f6; border-radius:14px; padding:20px 22px; margin-bottom:16px; }}
  .hero h1 {{ margin:6px 0 4px 0; font-size:1.4rem; color:#fff; }}
  .hero .sub {{ color:#cbd5e1; font-size:.88rem; }}
  .pill {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:.75rem; font-weight:700; text-transform:uppercase; letter-spacing:.04em; }}
  .pill.green {{ background:#065f46; color:#a7f3d0; }} .pill.blue {{ background:#1e40af; color:#bfdbfe; }} .pill.amber {{ background:#78350f; color:#fde68a; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:18px; margin-bottom:16px; }}
  .warn-card {{ border-color:#f59e0b; background:#1f1c14; }}
  h2 {{ margin:0 0 12px 0; font-size:1.05rem; color:var(--accent); border-bottom:1px solid var(--line); padding-bottom:6px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; }}
  .kv {{ background:#0f172a; border:1px solid var(--line); border-radius:9px; padding:11px 12px; }}
  .kv.hi-green {{ border-color:#10b981; background:#07281f; }} .kv.hi-blue {{ border-color:#38bdf8; background:#092238; }} .kv.hi-amber {{ border-color:#f59e0b; background:#291d08; }}
  .k {{ font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.03em; }}
  .v {{ font-size:1.08rem; font-weight:700; color:#fff; margin-top:2px; word-break:break-word; }}
  .kv .sub {{ font-size:.78rem; color:#cbd5e1; margin-top:2px; }}
  .banner {{ background:#0c2d48; border:1px solid #0284c7; border-radius:9px; padding:11px 14px; margin-top:12px; font-size:.9rem; color:#e0f2fe; }}
  .share-bar {{ margin-top:14px; display:flex; flex-wrap:wrap; gap:8px; }}
  .btn {{ display:inline-block; background:#0284c7; color:#fff; border:none; text-decoration:none; padding:8px 13px; border-radius:8px; font-size:.85rem; font-weight:600; cursor:pointer; }}
  .btn.green {{ background:#059669; }} .btn.blue {{ background:#2563eb; }} .btn.sec {{ background:#334155; }}
  .tbl-wrap {{ overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:.86rem; }}
  th, td {{ text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }}
  th {{ color:#94a3b8; font-size:.75rem; text-transform:uppercase; background:#0f172a; }}
  code {{ background:#0f172a; padding:2px 6px; border-radius:4px; color:#7dd3fc; font-size:.84em; }}
  .clean-list {{ margin:0; padding-left:18px; }} .clean-list li {{ margin-bottom:6px; }}
  .neg {{ color:#f87171; font-weight:700; }} .pos {{ color:#34d399; font-weight:700; }}
  footer {{ text-align:center; color:var(--muted); font-size:.78rem; margin-top:18px; }}
  @media print {{
    body {{ background:#fff; color:#111; padding:0; }}
    .no-print {{ display:none !important; }}
    .hero {{ background:#1b365d !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; }}
    .card, .kv {{ background:#fff; border-color:#cbd5e1; color:#111; }}
    .v, h2 {{ color:#1b365d; }} th {{ background:#f1f5f9; color:#334155; }}
  }}
</style>
<script>
function copyLink(url, btn) {{
  if (navigator.clipboard) {{
    navigator.clipboard.writeText(url).then(() => {{
      const orig = btn.innerText; btn.innerText = '✅ Link Copied!';
      setTimeout(() => btn.innerText = orig, 2200);
    }});
  }} else {{
    prompt('Copy shareable link:', url);
  }}
}}
</script>
</head>
<body>
<div class="wrap">
  <div class="hero">
    {badge_html}
    <h1>{esc(s['full_location'])}</h1>
    <div class="sub">{subtitle}</div>
  </div>

  {pricing_section}

  <div class="card">
    <h2>📍 Subject Parcel Profile &amp; Environmental Clearance</h2>
    <div class="grid">
      <div class="kv"><div class="k">Parcel ID (APN)</div><div class="v"><code>{esc(s['apn'])}</code></div><div class="sub">{esc(s['county'])} County, {esc(s['state'])}</div></div>
      <div class="kv"><div class="k">Lot Size &amp; Dimensions</div><div class="v">{s['acres']:.3f} Acres</div><div class="sub">{esc(s['dims_ft'])}</div></div>
      <div class="kv"><div class="k">County Market Value</div><div class="v">${s['county_val']:,.0f}</div><div class="sub">Land ${s['land_val']:,.0f} | Imp ${s['imp_val']:,.0f}</div></div>
      <div class="kv"><div class="k">Zoning / Property Class</div><div class="v">{esc(s['zoning'])}</div><div class="sub">{esc(s['subdivision'] or 'See Legal')}</div></div>
      <div class="kv"><div class="k">FEMA Flood Zone</div><div class="v">{esc(s['fema'])}</div><div class="sub">Live FEMA NFHL Check</div></div>
      <div class="kv"><div class="k">USFWS Wetlands</div><div class="v">{esc(s['wetland'])}</div><div class="sub">15m NWI Buffer Check</div></div>
    </div>
    <p style="margin-top:12px;font-size:.86rem;color:#cbd5e1;"><strong>Legal Description:</strong> <code>{esc(s['legal'][:260])}</code></p>
    <div class="share-bar no-print">
      {f"<a class='btn blue' href='{esc(ext['google_maps'])}' target='_blank'>📍 Google Maps Satellite</a>" if ext['google_maps'] else ""}
      <a class="btn sec" href="{esc(ext['zillow_sold'])}" target="_blank">🏠 Zillow Sold Comps</a>
      <a class="btn sec" href="{esc(ext['zillow_active'])}" target="_blank">🏷 Zillow Active Comps</a>
      {f"<a class='btn sec' href='{esc(s['assessor_url'])}' target='_blank'>🏛 County Assessor</a>" if s.get('assessor_url') else ""}
    </div>
  </div>

  {regime_html}
  {title_html}
  {contact_html}
  {adj_html}
  {flags_html}
  {comps_table}
  {homes_html}

  <footer>
    Prepared by <strong>{esc(BRAND_NAME)}</strong> • Data compiled from official public County GIS, FEMA NFHL &amp; USFWS NWI records. Informational market analysis only — verify survey, perc/septic, utilities, and title through a licensed closing agent.
  </footer>
</div>
</body>
</html>"""


def save_comp_report_to_obsidian(report: Dict[str, Any]) -> str:
    """Save the generated Comp & Offer Report as a clean Markdown dossier in Obsidian wiki/synthesis/."""
    s = report["subject"]
    c = report["comps"]
    p = report["pricing"]
    links = report["share_links"]
    ext = report["external_links"]

    safe_title = re.sub(r"[^A-Za-z0-9\s\-]", "", f"{s['apn']} {s['city']} {s['state']}").strip()
    safe_title = re.sub(r"\s+", " ", safe_title)[:65]
    fname = f"Comp Report - {safe_title}.md"
    base_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(base_dir, "wiki", "synthesis")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, fname)

    today = datetime.datetime.now().strftime("%Y-%m-%d")
    sold = c.get("sold_comps") or []
    assessed = c.get("assessed_comps") or []
    rows = sold if sold else assessed

    md = [
        "---",
        "category: synthesis",
        f"tags: [comp-report, {s['state'].lower()}, land-flipping, valuation]",
        f"created: {today}",
        f"updated: {today}",
        "sources:",
        f'  - "[Live Investor Comp Report]({links["investor_url"]})"',
        "---",
        "",
        f"# Comp & Offer Report — {s['full_location']} (`{s['apn']}`)",
        "",
        f"**Generated:** {report['generated_at']} | **Source:** {s['raw_source']} | **Grade:** **{p['deal_grade']}**",
        "",
        "## Shareable Links",
        f"* **Internal Investor Deal Desk:** {links['investor_url']}",
        f"* **Shareable Buyer Brief (Hides MAO/Spread):** {links['buyer_url']}",
        f"* **Shareable Seller Offer Brief (Hides Spread):** {links['seller_url']}",
        f"* **Zillow Sold Comps:** {ext['zillow_sold']} | **Zillow Active Comps:** {ext['zillow_active']}",
        "",
        "## Subject & Offer Matrix",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| **Parcel ID (APN)** | `{s['apn']}` ({s['county']} County, {s['state']}) |",
        f"| **Lot Size / Dims** | `{s['acres']:.3f} ac` ({s['dims_ft']}) |",
        f"| **FEMA Flood / Wetland** | `{s['fema']}` / `{s['wetland']}` |",
        f"| **County Market Value** | `\\${s['county_val']:,.0f}` (Land `\\${s['land_val']:,.0f}` / Imp `\\${s['imp_val']:,.0f}`) |",
        f"| **Estimated Retail Value (ERV)** | **`\\${p['erv']:,.0f}`** (`\\${p['erv_low']:,.0f}` – `\\${p['erv_high']:,.0f}`) |",
        f"| **Seller Opening / MAO** | **`\\${p['seller_opening_offer']:,.0f}`** / **`\\${p['seller_mao']:,.0f}`** |",
        f"| **Tax Auction Max Bid** | **`\\${p['auction_max_bid']:,.0f}`** |",
        f"| **Buyer Wholesale Price** | **`\\${p['buyer_wholesale_price']:,.0f}`** (Est. Spread: `\\${p['est_wholesale_spread']:,.0f}`) |",
        f"| **Owner-Finance CFD Option** | `\\${p['cfd_price']:,.0f}` (`\\${p['cfd_down']:,.0f}` down, `\\${p['cfd_monthly']:,.0f}/mo` × `{p['cfd_months']}` mos) |",
        f"| **Recommended Exit** | {p['exit_strategy']} |",
        "",
    ]

    if rows:
        md.append(f"## Comparable Parcels ({len(rows)} within {c.get('radius_miles', 1.0)} mi)")
        md.append("| # | APN | Address | Acres | Price / Value | Distance | Date |")
        md.append("| :---: | :--- | :--- | :---: | :---: | :---: | :---: |")
        for idx, cp in enumerate(rows, 1):
            md.append(
                f"| {idx} | `{cp['apn']}` | {cp['address']} | {cp['acres']:.3f} | `\\${cp['price']:,.0f}` | {cp['distance_mi']:.2f} mi | {cp['sale_date']} |"
            )

    if report.get("title_screen"):
        md.append(format_checklist_wiki_section(report.get("title_screen")))

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    return out_path


# ==============================================================================
# LAND PORTAL COMP-FIRST -> OFFER BANDS -> $0-COST LEAD CAMPAIGN PIPELINE
# ==============================================================================

def _rounddown_1k(val: float) -> float:
    if val <= 0:
        return 0.0
    if val < 5000:
        return float(int(val // 100) * 100)
    return float(int(val // 1000) * 1000)


def compute_scaling_offer_bands(
    erv: float,
    is_vacant: bool,
    fatal_flags: List[str],
    caution_flags: List[str],
    closing_costs: float = 2500.0,
) -> Dict[str, Any]:
    """
    3-Band Land Offer Calculator (ROUNDDOWN to nearest $1,000, $10k min spread floor,
    Assignment <= $20k vs Double Close > $20k).
    """
    if erv <= 0:
        return {
            "band": "N/A",
            "opening_offer": 0.0,
            "hard_mao": 0.0,
            "est_wholesale_exit": 0.0,
            "est_spread_at_open": 0.0,
            "est_spread_at_mao": 0.0,
            "exit_strategy": "VERIFY VALUE FIRST",
            "verdict": "CONDITIONAL",
            "verdict_reason": "No verified retail value yet — confirm local sold comps before offering.",
        }

    if erv < 100000:
        band = "Band 1 (<$100k | 50% Open)"
        open_pct, mao_pct, dispo_pct = 0.50, 0.55, 0.80
    elif erv <= 250000:
        band = "Band 2 ($100k-$250k | 50%-60%)"
        open_pct, mao_pct, dispo_pct = 0.50, 0.60, 0.85
    else:
        band = "Band 3 (>$250k | 70%-80%)"
        open_pct, mao_pct, dispo_pct = 0.70, 0.80, 0.90

    est_wholesale = _rounddown_1k(erv * dispo_pct)
    raw_open = _rounddown_1k(erv * open_pct)
    raw_mao = _rounddown_1k(erv * mao_pct)
    # Enforce $10k minimum spread floor where feasible (dispo - $10,000 - closing_costs)
    spread_capped_mao = _rounddown_1k(max(0.0, est_wholesale - 10000.0 - closing_costs))
    hard_mao = min(raw_mao, spread_capped_mao) if spread_capped_mao > 0 else raw_mao
    opening_offer = min(raw_open, hard_mao) if hard_mao > 0 else raw_open
    if opening_offer > 0 and hard_mao == opening_offer and raw_open >= 5000:
        opening_offer = _rounddown_1k(hard_mao * 0.88)

    spread_at_open = max(0.0, est_wholesale - opening_offer - closing_costs)
    spread_at_mao = max(0.0, est_wholesale - hard_mao - closing_costs)

    if spread_at_open > 20000:
        exit_strategy = "DOUBLE CLOSE (Spread > $20k)"
    elif spread_at_open >= 10000:
        exit_strategy = "ASSIGNMENT CONTRACT (Spread <= $20k)"
    else:
        exit_strategy = "THIN SPREAD (< $10k) — Discount Further or Pass"

    if fatal_flags or not is_vacant:
        verdict = "PASS"
        reason = "; ".join(fatal_flags or ["Improved lot (existing building)"])
    elif spread_at_open < 10000:
        verdict = "PASS"
        reason = f"Projected spread (${spread_at_open:,.0f}) below $10,000 wholesale floor"
    elif caution_flags:
        verdict = "CONDITIONAL"
        reason = "; ".join(caution_flags[:2])
    else:
        verdict = "GO"
        reason = f"Clean vacant lot w/ ${spread_at_open:,.0f} est. spread at opening offer"

    return {
        "band": band,
        "opening_offer": opening_offer,
        "hard_mao": hard_mao,
        "est_wholesale_exit": est_wholesale,
        "est_spread_at_open": spread_at_open,
        "est_spread_at_mao": spread_at_mao,
        "exit_strategy": exit_strategy,
        "verdict": verdict,
        "verdict_reason": reason,
    }


def analyze_landportal_link(raw_query: str) -> Dict[str, Any]:
    """
    Comp-First Land Portal Link Analyzer ($0 Paid API spend):
      1. Decode Land Portal URL (Base64 FIPS + APN + ll_uuid) or direct APN/address.
      2. Pull live parcel GIS + 5 Pre-Offer Deal Killers + Live Comps FIRST.
      3. Compute 3-Band Offer & MAO + GO / CONDITIONAL / PASS verdict.
      4. Attach $0-cost Owner/Mailing, Multi-Lot Holdings, Free Skip-Trace Links & 1-Segment SMS Opener
         ready for ReplySmart's built-in Skip Trace tab.
    """
    lp = parse_landportal_url(raw_query)
    report = generate_comp_report(raw_query, allow_paid_api=False)
    if not report:
        return {
            "status": "needs_address" if lp else "not_found",
            "landportal": lp,
            "query": raw_query,
            "message": (
                f"Decoded Land Portal parcel `{lp['apn']}` ({lp['state']} FIPS {lp['fips']}), "
                f"but this town uses alternate CAMA IDs in statewide GIS. "
                f"Re-run with the street address appended (e.g. `/lp <url> 123 Main St, Town, {lp['state']}`) "
                f"or run your local Land Portal browser list pipeline."
                if lp else f"Could not resolve parcel `{raw_query}`."
            ),
        }

    s = report["subject"]
    p = report["pricing"]
    c = report["comps"]
    ct = report["contact"]

    # Screen 5 Pre-Offer Deal Killers + Unbuyable Entity Filter (Govt/Utility/Telecom/HOA)
    fatal_flags: List[str] = []
    caution_flags: List[str] = []
    owner_u = str(s.get("owner") or "").upper()
    if any(k in owner_u for k in (
        "TOWN OF ", "CITY OF ", "STATE OF ", "COUNTY OF ", "UNITED STATES", "MUNICIPAL",
        "LIGHT & POWER", "LIGHT AND POWER", "EVERSOURCE", "COMMUNICAT", "TELECOM",
        "WATER CO", "FIRE DEPT", "RAILROAD", "RAILWAY", "HOMEOWNERS ASSOC", "CONDO ASSOC",
    )):
        fatal_flags.append(f"Government / Utility / Telecom / HOA Owner ({s.get('owner')})")
    if not s.get("is_vacant", True):
        fatal_flags.append(f"Existing Building/Structure (${float(s.get('imp_val') or 0):,.0f})")
    fema_u = str(s.get("fema") or "").upper()
    if "ZONE VE" in fema_u or "FLOODWAY" in fema_u:
        fatal_flags.append(f"High-Risk Coastal/Floodway ({s.get('fema')})")
    elif any(z in fema_u for z in ("ZONE AE", "ZONE A ", "ZONE AO", "ZONE AH")) or "SFHA=T" in fema_u:
        caution_flags.append(f"FEMA 100-Yr Floodplain ({s.get('fema')})")
    wet_u = str(s.get("wetland") or "").upper()
    if wet_u and "NONE" not in wet_u and "VERIFY" not in wet_u:
        caution_flags.append(f"USFWS Wetland ({s.get('wetland')})")
    min_side = float(s.get("min_side_ft") or 999.0)
    acres = float(s.get("acres") or 0.0)
    if (0 < min_side < 35) or (0 < acres < 0.05):
        fatal_flags.append(f"Narrow Sliver / Tiny Lot ({s.get('dims_ft')}, {acres:.3f} ac)")
    addr_u = str(s.get("address") or "").strip().upper()
    if not addr_u or addr_u.startswith("0 ") or not re.match(r"^\d+", addr_u):
        caution_flags.append("Unaddressed lot — verify legal road access & utilities")
    if not c.get("sold_comps"):
        caution_flags.append("Verify 3 MLS sold comps on Zillow before final offer")

    # Offer Bands computed strictly from comped ERV FIRST
    offer_plan = compute_scaling_offer_bands(
        erv=float(p.get("erv") or 0.0),
        is_vacant=bool(s.get("is_vacant", True)),
        fatal_flags=fatal_flags,
        caution_flags=caution_flags,
    )

    # Multi-lot ownership check (CT fast town-scoped check)
    other_lots: List[Dict[str, Any]] = []
    if str(s.get("state") or "").upper() == "CT" and s.get("city") and s.get("owner"):
        other_lots = fetch_ct_owner_other_parcels(s["city"], s["owner"], exclude_apn=s.get("apn", ""))

    # Build 1-segment (<=125 chars) ReplySmart SMS opener (LLC-safe vs Individual)
    city_lbl = s.get("city") or s.get("county") or "the area"
    addr_lbl = s.get("address") or f"your lot in {city_lbl}"
    is_ent = bool(ct.get("is_entity"))
    first_nm = ct.get("first_name") or ""
    if (not is_ent) and first_nm and len(first_nm) >= 2:
        rs_sms = f"Hi {first_nm}, this is Chetan. I'm interested in your lot at {addr_lbl} in {city_lbl}. Have you considered selling?"
    else:
        rs_sms = f"Hi, this is Chetan. We're interested in your property at {addr_lbl} in {city_lbl}. Have you considered selling?"

    return {
        "status": "ok",
        "landportal": lp,
        "deal_killers": {"fatal": fatal_flags, "caution": caution_flags},
        "offer_plan": offer_plan,
        "other_parcels_same_owner": other_lots,
        "replysmart_sms_1seg": rs_sms,
        "report": report,
    }


def format_landportal_telegram_html(res: Dict[str, Any]) -> str:
    """Render a compact Comp-First -> Offer Band -> $0-Cost Lead Card for Telegram (<3700 chars)."""
    esc = html.escape
    if res.get("status") != "ok":
        lp = res.get("landportal") or {}
        if lp:
            return (
                "🌐 <b>LAND PORTAL LINK DECODED (NEEDS STREET ADDRESS)</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>State / FIPS:</b> <code>{esc(lp.get('state') or 'N/A')}</code> (<code>{esc(lp.get('fips') or 'N/A')}</code>)\n"
                f"• <b>Decoded APN:</b> <code>{esc(lp.get('apn') or 'N/A')}</code>\n"
                f"• <b>UUID:</b> <code>{esc(lp.get('ll_uuid') or 'N/A')}</code>\n\n"
                "⚠️ <i>This town uses alternate CAMA IDs in statewide GIS.</i>\n"
                f"👉 Re-send with the street address appended:\n"
                f"<code>/lp {esc(lp.get('url', ''))} 123 Main St, City, {esc(lp.get('state') or 'CT')}</code>\n"
                "<i>Or run your local Land Portal browser list pipeline to auto-read the card!</i>"
            )
        return f"❌ {esc(res.get('message') or 'Could not analyze Land Portal link.')}"

    rep = res["report"]
    s = rep["subject"]
    c = rep["comps"]
    p = rep["pricing"]
    ct = rep["contact"]
    op = res["offer_plan"]
    dk = res["deal_killers"]
    links = rep["share_links"]
    ext = rep["external_links"]
    other_lots = res.get("other_parcels_same_owner") or []

    v_badge = "🟢 GO" if op["verdict"] == "GO" else ("🟡 CONDITIONAL" if op["verdict"] == "CONDITIONAL" else "🔴 PASS")
    lines = [
        f"🌐 <b>LAND PORTAL COMP-FIRST ANALYSIS — {v_badge}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>{esc(s['full_location'])}</b>",
        f"🏷 <b>APN:</b> <code>{esc(s['apn'])}</code> | <b>{s['acres']:.3f} ac</b> ({esc(s['dims_ft'])})",
        f"🏛 <b>Zone:</b> {esc(s['zoning'])} | <b>County Val:</b> ${s['county_val']:,.0f} (Land ${s['land_val']:,.0f})",
        f"🌊 <b>FEMA:</b> {esc(s['fema'])} | 🌿 <b>Wetland:</b> {esc(s['wetland'])}",
    ]
    if s.get("last_sale_price", 0) > 0:
        lines.append(f"📜 <b>Last Sale:</b> ${s['last_sale_price']:,.0f} on {esc(str(s.get('last_sale_date') or 'N/A'))}")

    # Step 1: Deal Killers & Comps FIRST
    lines.append("\n<b>1️⃣ COMP &amp; DEAL-KILLER SCREEN (FIRST)</b>")
    if dk["fatal"]:
        lines.append(f"⛔ <b>Fatal Flags:</b> {esc('; '.join(dk['fatal']))}")
    elif dk["caution"]:
        lines.append(f"⚠️ <b>Verify First:</b> {esc('; '.join(dk['caution'][:2]))}")
    else:
        lines.append("✅ <b>5-Point Screen:</b> Clean vacant lot (no flood/wetland/sliver/bldg traps)")

    sold = c.get("sold_comps") or []
    if sold:
        lines.append(f"📊 <b>Live Sold Comps ({len(sold)} within {c.get('radius_miles', 1.0):.1f} mi):</b>")
        for cp in sold[:3]:
            lines.append(f"  • {esc(cp['address'][:28])} ({cp['acres']:.2f}ac): <b>${cp['price']:,.0f}</b> ({cp['distance_mi']:.1f}mi)")
    else:
        lines.append(f"📊 <b>Basis:</b> {esc(p.get('basis_method', 'Assessed / Area Comps'))} — <a href=\"{ext['zillow_sold']}\">Verify Zillow Sold</a>")

    # Step 2: Suggested Campaign Offer Math
    lines.extend([
        "\n<b>2️⃣ SUGGESTED SELLER OFFER &amp; EXIT</b>",
        f"💎 <b>Est. Retail (ERV):</b> <b>${p['erv']:,.0f}</b> (${p['erv_low']:,.0f}–${p['erv_high']:,.0f})",
        f"📐 <b>Offer Tier:</b> {esc(op['band'])}",
        f"🎯 <b>Opening Offer:</b> <b>${op['opening_offer']:,.0f}</b> | <b>Hard MAO:</b> <b>${op['hard_mao']:,.0f}</b>",
        f"💰 <b>Est. Dispo:</b> ${op['est_wholesale_exit']:,.0f} | <b>Spread @ Open:</b> <b>${op['est_spread_at_open']:,.0f}</b>",
        f"🔀 <b>Exit:</b> {esc(op['exit_strategy'])}",
    ])

    # Step 3: Free Owner / Mailing & ReplySmart Prep ($0 Paid API)
    owner_tag = "🏢 Entity (LLC-Safe SMS)" if ct.get("is_entity") else "👤 Individual"
    lines.extend([
        "\n<b>3️⃣ LEAD CONTACT PREP ($0 PAID API)</b>",
        f"• <b>Owner:</b> <code>{esc(ct.get('owner_clean') or s.get('owner') or 'See County')}</code> ({owner_tag})",
        f"• <b>Mailing:</b> <code>{esc(ct.get('mailing_address') or s.get('mailing_address') or 'See County')}</code>",
    ])
    if other_lots:
        extra_str = ", ".join(f"{x['address'] or x['apn']} (${x['appraised_land']+x['appraised_bldg']:,.0f})" for x in other_lots[:3])
        lines.append(f"🔥 <b>Multi-Lot Owner ({len(other_lots)} more in town):</b> {esc(extra_str)}")

    ll = ct.get("lookup_links") or {}
    free_parts = []
    if ll.get("reverse_mailing_tps"):
        free_parts.append(f"<a href=\"{ll['reverse_mailing_tps']}\">TPS Mailing</a>")
    if ll.get("reverse_mailing_fps"):
        free_parts.append(f"<a href=\"{ll['reverse_mailing_fps']}\">FPS Mailing</a>")
    if ll.get("truepeoplesearch"):
        free_parts.append(f"<a href=\"{ll['truepeoplesearch']}\">TPS Name</a>")
    if ll.get("sos_registry"):
        free_parts.append(f"<a href=\"{ll['sos_registry']}\">State SOS</a>")
    if free_parts:
        lines.append("🔎 <b>Free Lookup:</b> " + " | ".join(free_parts))

    lines.append(f"💬 <b>1-Seg SMS:</b> <code>{esc(res['replysmart_sms_1seg'])}</code>")
    lines.append(
        f"🔗 <a href=\"{links['investor_url']}\">Full Desk</a> | "
        f"<a href=\"{ext['zillow_sold']}\">Zillow Sold</a> | "
        f"<a href=\"{ext['google_maps']}\">Maps</a>"
    )
    lines.append(f"<i>$0 paid API used — ready for ReplySmart Skip Trace, or run <code>/contact {esc(s['apn'])}</code> for Tracerfy.</i>")
    return "\n".join(lines)[:3950]
