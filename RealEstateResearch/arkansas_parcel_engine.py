"""
Arkansas Statewide 75-County Real Estate, Tax Deed (COSL) & Bid4Assets Intelligence Engine
Queries the official Arkansas GIS Office Statewide Parcels FeatureServer (PARCEL_POLYGON_CAMP),
enriches live with FEMA NFHL Flood Zones, USFWS NWI Wetlands, 75m neighboring parcel development
density, lot dimensions, and automatic Arkansas underwriting trap detection:
  - Unbuildable narrow slivers (<35 ft wide or strip legals)
  - Fairfield Bay POA carrying-cost trap ($48-$58/mo mandatory dues)
  - Cherokee Village / Horseshoe Bend / Bella Vista / Hot Springs Village SID & POA survival risks
  - Urban city mowing & demolition lien alerts (Pine Bluff, West Helena, Blytheville, Little Rock)
  - Arkansas COSL post-July 1, 2023 zero post-sale redemption & Limited Warranty Deed rules
  - Bid4Assets private-auction fee awareness ($100 min BP + $500 closing fee check)
"""

import re
import math
import html
import requests
from typing import Dict, List, Optional, Any

AR_GIS_PARCELS_URL = (
    "https://gis.arkansas.gov/arcgis/rest/services/FEATURESERVICES/"
    "Planning_Cadastre/FeatureServer/6/query"
)
FEMA_NFHL_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
USFWS_NWI_URL = "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0/query"

COSL_SEARCH_URL = "https://www.cosl.org/RealEstate/Default.aspx"
ACT_DATASCOUT_URL = "https://www.actdatascout.com/RealProperty/Arkansas"

# All 75 Official Arkansas Counties
AR_ALL_75_COUNTIES = [
    "Arkansas", "Ashley", "Baxter", "Benton", "Boone", "Bradley", "Calhoun", "Carroll",
    "Chicot", "Clark", "Clay", "Cleburne", "Cleveland", "Columbia", "Conway", "Craighead",
    "Crawford", "Crittenden", "Cross", "Dallas", "Desha", "Drew", "Faulkner", "Franklin",
    "Fulton", "Garland", "Grant", "Greene", "Hempstead", "Hot Spring", "Howard",
    "Independence", "Izard", "Jackson", "Jefferson", "Johnson", "Lafayette", "Lawrence",
    "Lee", "Lincoln", "Little River", "Logan", "Lonoke", "Madison", "Marion", "Miller",
    "Mississippi", "Monroe", "Montgomery", "Nevada", "Newton", "Ouachita", "Perry",
    "Phillips", "Pike", "Poinsett", "Polk", "Pope", "Prairie", "Pulaski", "Randolph",
    "St. Francis", "Saline", "Scott", "Searcy", "Sebastian", "Sevier", "Sharp", "Stone",
    "Union", "Van Buren", "Washington", "White", "Woodruff", "Yell",
]

# Counties whose bare names collide with existing IL / CO / IN / MD bot commands or street names.
# These still work via `/ar <county> <query>`, `<county> AR <query>`, or raw AR APN (`XXX-XXXXX-XXX`).
AR_COLLIDING_COUNTY_KEYS = {
    "boone", "fulton", "jackson", "madison", "white", "montgomery", "carroll",
    "calhoun", "clark", "crawford", "franklin", "greene", "howard", "johnson",
    "lawrence", "lee", "lincoln", "logan", "marion", "monroe", "perry", "pike",
    "pope", "pulaski", "randolph", "saline", "scott", "union", "washington",
}

# Verified Tax Collector contacts & local risk notes for priority investor counties
AR_PRIORITY_COUNTY_INFO: Dict[str, Dict[str, Any]] = {
    "vanburen": {
        "name": "Van Buren",
        "region": "Ozark Foothills (Fairfield Bay / Greers Ferry)",
        "collector_phone": "(501) 745-8550",
        "collector_url": "https://www.vanburencountyar.gov/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Fairfield Bay POA ($48-$58/mo mandatory dues on vacant lots). Verify FFBCCI dues before closing.",
    },
    "sharp": {
        "name": "Sharp",
        "region": "Ozark Resort Corridor (Cherokee Village / Horseshoe Bend / Ash Flat)",
        "collector_phone": "(870) 994-7334",
        "collector_url": "https://sharpcountyar.com/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Cherokee Village SID (870-257-2468) & Horseshoe Bend assessments often SURVIVE COSL tax sales!",
    },
    "fulton": {
        "name": "Fulton",
        "region": "Ozark Resort Corridor (Cherokee Village North / Salem)",
        "collector_phone": "(870) 895-3592",
        "collector_url": "https://fultoncountyar.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Cherokee Village SID (870-257-2468) spans Sharp & Fulton Counties; verify surviving SID balance.",
    },
    "jefferson": {
        "name": "Jefferson",
        "region": "Central/Delta (Pine Bluff / Watson Chapel)",
        "collector_phone": "(870) 541-5313",
        "collector_url": "https://www.jeffcotax.org/",
        "portal_url": "https://www.jeffcotax.org/",
        "risk_profile": "Verify City of Pine Bluff weed/mowing & demolition liens before buying urban infill lots.",
    },
    "phillips": {
        "name": "Phillips",
        "region": "Arkansas Delta (West Helena / Helena)",
        "collector_phone": "(870) 338-5535",
        "collector_url": "https://taxpayment.countyservice.net/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Watch for narrow unbuildable lot slivers (e.g. 22-ft strips), levee taxes & city mowing liens.",
    },
    "mississippi": {
        "name": "Mississippi",
        "region": "Northeast Delta (Blytheville / Osceola)",
        "collector_phone": "(870) 763-6841",
        "collector_url": "https://www.mississippicountyar.org/",
        "portal_url": "https://www.propertytax.ark.org/mississippi",
        "risk_profile": "Check Blytheville condemnation/mowing liens and drainage/levee district assessments.",
    },
    "cleburne": {
        "name": "Cleburne",
        "region": "Greers Ferry Lake / Heber Springs / Fairfield Bay East",
        "collector_phone": "(501) 362-8145",
        "collector_url": "https://www.cleburnecountyar.com/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Strong Greers Ferry Lake retail comps; watch Fairfield Bay POA portion ($48-$58/mo).",
    },
    "izard": {
        "name": "Izard",
        "region": "Ozarks (Horseshoe Bend / Melbourne)",
        "collector_phone": "(870) 368-4316",
        "collector_url": "https://izardcountyar.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Horseshoe Bend resort lots; verify road buildout & local improvement district dues.",
    },
    "benton": {
        "name": "Benton",
        "region": "Northwest Arkansas Boom (Bentonville / Bella Vista / Rogers)",
        "collector_phone": "(479) 271-1040",
        "collector_url": "https://bentoncountyar.gov/collector/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "High-demand NWA growth corridor; Bella Vista POA dues (~$16-$40/mo) & perc/septic slope checks.",
    },
    "garland": {
        "name": "Garland",
        "region": "Hot Springs / Hot Springs Village",
        "collector_phone": "(501) 622-3710",
        "collector_url": "https://www.garlandcounty.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Hot Springs Village POA dues (~$45-$95/mo) are strict; verify HSV arrears vs. city lots.",
    },
    "pulaski": {
        "name": "Pulaski",
        "region": "Little Rock Metro",
        "collector_phone": "(501) 340-6040",
        "collector_url": "https://www.pulaskicountytreasurer.net/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Metro liquidity; verify Little Rock / North Little Rock code enforcement & demo liens.",
    },
    "craighead": {
        "name": "Craighead",
        "region": "Northeast AR Growth (Jonesboro)",
        "collector_phone": "(870) 933-4560",
        "collector_url": "https://www.craigheadcounty.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Strong Jonesboro retail market; check drainage/improvement district fees.",
    },
    "faulkner": {
        "name": "Faulkner",
        "region": "Conway Metro Growth",
        "collector_phone": "(501) 450-4921",
        "collector_url": "https://www.faulknercounty.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Growing Conway commuter market; check city utility access and FEMA flood zones.",
    },
    "baxter": {
        "name": "Baxter",
        "region": "Mountain Home / Norfork & Bull Shoals Lakes",
        "collector_phone": "(870) 425-8300",
        "collector_url": "https://www.baxtercounty.org/",
        "portal_url": ACT_DATASCOUT_URL,
        "risk_profile": "Popular Ozark lake retirement market; check septic perc & road frontage.",
    },
}

# Build full 75-county map + alias index
AR_COUNTIES_75: Dict[str, Dict[str, Any]] = {}
AR_COUNTY_ALIASES: Dict[str, str] = {}

for _cname in AR_ALL_75_COUNTIES:
    _key = re.sub(r"[^a-z]", "", _cname.lower())
    _meta = dict(AR_PRIORITY_COUNTY_INFO.get(_key, {}))
    _meta.setdefault("name", _cname)
    _meta.setdefault("region", "Arkansas Statewide (COSL Tax Deed)")
    _meta.setdefault("collector_phone", "Check County Collector / cosl.org")
    _meta.setdefault("collector_url", COSL_SEARCH_URL)
    _meta.setdefault("portal_url", ACT_DATASCOUT_URL)
    _meta.setdefault("risk_profile", "Arkansas COSL Tax Deed (no post-sale redemption since July 2023). Verify SID/POA/mowing liens.")
    _meta["key"] = _key
    AR_COUNTIES_75[_key] = _meta
    AR_COUNTY_ALIASES[_key] = _key
    AR_COUNTY_ALIASES[_cname.lower()] = _key
    if "." in _cname:
        AR_COUNTY_ALIASES[_cname.lower().replace(".", "")] = _key

# High-value city/resort aliases -> Arkansas county key (require AR context or direct /ar command)
AR_CITY_ALIASES = {
    "fairfield bay": "vanburen",
    "fairfieldbay": "vanburen",
    "cherokee village": "sharp",
    "cherokeevillage": "sharp",
    "horseshoe bend": "sharp",
    "horseshoebend": "sharp",
    "ash flat": "sharp",
    "pine bluff": "jefferson",
    "pinebluff": "jefferson",
    "watson chapel": "jefferson",
    "west helena": "phillips",
    "westhelena": "phillips",
    "helena-west helena": "phillips",
    "blytheville": "mississippi",
    "osceola": "mississippi",
    "heber springs": "cleburne",
    "bella vista": "benton",
    "bentonville": "benton",
    "hot springs": "garland",
    "hot springs village": "garland",
    "little rock": "pulaski",
    "jonesboro": "craighead",
    "mountain home": "baxter",
    "conway": "faulkner",
    "fayetteville": "washington",
    "fort smith": "sebastian",
}

# Safe standalone slash-command counties (non-colliding with MD/CO/IL/IN)
AR_STANDALONE_SLASH_COUNTIES = {
    k for k in AR_COUNTIES_75.keys() if k not in AR_COLLIDING_COUNTY_KEYS
}


def normalize_ar_county(text: str) -> Optional[str]:
    """Resolve an Arkansas county name or resort/city alias to canonical key (e.g. 'vanburen')."""
    if not text:
        return None
    clean = re.sub(r"\b(county|co\.?|ar|arkansas)\b", "", str(text).lower()).strip(" ,.-/")
    if not clean:
        return None
    if clean in AR_COUNTY_ALIASES:
        return AR_COUNTY_ALIASES[clean]
    compact = re.sub(r"[^a-z]", "", clean)
    if compact in AR_COUNTY_ALIASES:
        return AR_COUNTY_ALIASES[compact]
    if clean in AR_CITY_ALIASES:
        return AR_CITY_ALIASES[clean]
    if compact in AR_CITY_ALIASES:
        return AR_CITY_ALIASES[compact]
    return None


def is_arkansas_apn_pattern(query: str) -> bool:
    """
    Detect standard Arkansas 3-segment hyphenated APN patterns without colliding with
    Illinois (4-5 segments), Colorado (R/N/M/P + digits or 4-3-2-3), or Indiana (6 segments).
    Examples:
      888-00040-000      (Sharp / Cherokee Village)
      930-22597-000      (Jefferson / Pine Bluff)
      703-03891-000      (Phillips / West Helena)
      305-04011-000      (Mississippi / Blytheville)
      4400-08110-0000    (Van Buren / Fairfield Bay)
      01-01234-000       (2-5-3 format in select AR counties)
    """
    q = str(query or "").strip()
    if not q:
        return False
    # Exact 3-segment AR APN formats
    if re.match(r"^\d{3,4}-\d{5}-\d{3,4}$", q):
        return True
    if re.match(r"^\d{2}-\d{5}-\d{3,4}$", q):
        return True
    # Query containing an embedded AR APN (e.g. "Sharp 888-00040-000" or "AR 4400-08110-0000")
    if re.search(r"(?<!\d|-)\d{3,4}-\d{5}-\d{3,4}(?!\d|-)", q):
        return True
    return False


def extract_arkansas_apn(query: str) -> Optional[str]:
    """Extract the hyphenated Arkansas APN token if present in query."""
    m = re.search(r"(?<!\d|-)\d{2,4}-\d{5}-\d{3,4}(?!\d|-)", str(query or "").strip())
    return m.group(0) if m else None


def _query_fema_flood(lat: float, lon: float) -> str:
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


def _query_nwi_wetland(lat: float, lon: float) -> str:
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
            wtypes = sorted(set(x["attributes"].get("WETLAND_TYPE", "") for x in feats if x["attributes"].get("WETLAND_TYPE")))
            if wtypes:
                return ", ".join(wtypes)
        return "None"
    except Exception:
        return "None (Verify)"


def _query_neighbors_75m(lat: float, lon: float, self_apn: str) -> Dict[str, Any]:
    out = {"total": 0, "developed": 0, "max_home_val": 0.0, "sample": []}
    try:
        r = requests.get(
            AR_GIS_PARCELS_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "distance": 75,
                "units": "esriSRUnit_Meter",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "parcelid,adrlabel,ownername,landvalue,impvalue,totalvalue",
                "returnGeometry": "false",
                "f": "json",
            },
            timeout=10,
        ).json()
        for nf in r.get("features", []):
            a = nf["attributes"]
            if a.get("parcelid") == self_apn:
                continue
            out["total"] += 1
            imp = float(a.get("impvalue") or 0.0)
            tot = float(a.get("totalvalue") or 0.0)
            if imp > 0:
                out["developed"] += 1
                if tot > out["max_home_val"]:
                    out["max_home_val"] = tot
            if len(out["sample"]) < 4:
                out["sample"].append({
                    "apn": a.get("parcelid"),
                    "addr": (a.get("adrlabel") or "").strip(),
                    "owner": (a.get("ownername") or "").strip(),
                    "total": tot,
                    "imp": imp,
                })
    except Exception:
        pass
    return out


def analyze_arkansas_risks_and_grade(rec: Dict[str, Any]) -> Dict[str, Any]:
    """
    Automatic Arkansas flip/tax-deed underwriting grader and trap detector.
    """
    flags: List[str] = []
    county_low = re.sub(r"[^a-z]", "", str(rec.get("county") or "").lower())
    nbhd = str(rec.get("nbhd") or "").upper()
    city = str(rec.get("city") or "").upper()
    subd = str(rec.get("subdivision") or "").upper()
    legal = str(rec.get("legal") or "").upper()
    owner = str(rec.get("owner") or "").upper()
    fema = str(rec.get("fema") or "")
    wetland = str(rec.get("wetland") or "None")

    tot_val = float(rec.get("actual_val") or 0.0)
    imp_val = float(rec.get("imp_val") or 0.0)
    acres = float(rec.get("acres") or 0.0)
    min_side_ft = float(rec.get("min_side_ft") or 999.0)
    nbr_dev = int(rec.get("neighbors_developed") or 0)
    nbr_tot = int(rec.get("neighbors_total") or 0)

    is_sliver = False
    is_poa_trap = False
    is_flood_wet = False

    # 1. Narrow / Unbuildable Sliver Detector
    if (
        (0 < min_side_ft < 35)
        or (0 < acres < 0.08 and imp_val == 0)
        or bool(re.search(r"\b(STRIP|ALLEY|EASEMENT|22'\s*N&S|10'\s*OFF|15'\s*OFF|20'\s*OFF)\b", legal))
    ):
        is_sliver = True
        flags.append(f"🔴 UNBUILDABLE SLIVER RISK: {rec.get('dims_ft') or f'{acres:.3f} ac'} — verify minimum lot width before bidding!")

    # 2. Fairfield Bay POA Trap
    if nbhd.startswith("FFBAY") or "FAIRFIELD BAY" in city or "FAIRFIELD BAY" in subd:
        is_poa_trap = True
        flags.append("🔴 FAIRFIELD BAY POA TRAP: Mandatory $48–$58/mo ($576–$696/yr) ongoing POA dues forever on vacant lots!")

    # 3. Hot Springs Village / Bella Vista POA
    if "HOT SPRINGS VILLAGE" in subd or "HOT SPRINGS VILLAGE" in city:
        is_poa_trap = True
        flags.append("🟠 HOT SPRINGS VILLAGE POA: Ongoing monthly POA dues ($45–$95/mo) apply immediately upon taking title.")
    if "BELLA VISTA" in subd or "BELLA VISTA" in city:
        flags.append("🟡 BELLA VISTA POA: Monthly POA dues (~$16–$40/mo) apply; confirm perc/slope buildability.")

    # 4. Cherokee Village / Horseshoe Bend SID Survival Trap
    if county_low in ("sharp", "fulton", "izard") or "CHEROKEE" in city or "HORSESHOE" in city:
        flags.append("🟠 ARKANSAS SID SURVIVAL ALERT: Special Improvement District arrears (CVSID 870-257-2468 / Sharp Co 870-994-7334) often SURVIVE COSL tax deeds!")

    # 5. Urban City Mowing / Demolition Lien Alert
    if county_low in ("jefferson", "phillips", "mississippi", "pulaski", "crittenden", "sebastian") or any(
        c in city for c in ("PINE BLUFF", "WEST HELENA", "HELENA", "BLYTHEVILLE", "LITTLE ROCK")
    ):
        if imp_val == 0:
            flags.append("🟡 CITY MOWING / DEMO LIEN CHECK: Call City Clerk/Code Enforcement to confirm zero unpaid weed-abatement or demolition liens.")

    # 6. Flood / Wetland check
    if "SFHA=T" in fema or re.search(r"\b(AE|AH|AO|VE|A)\s*\(SFHA=T\)", fema):
        is_flood_wet = True
        flags.append(f"🔴 FEMA FLOODPLAIN: {fema} — elevation/flood insurance required.")
    if wetland not in ("None", "None (Verify)", ""):
        is_flood_wet = True
        flags.append(f"🟠 USFWS WETLAND HIT: {wetland}")

    # 7. COSL / Tax-Forfeited / Wholesaler Flip Detection
    if "(CERT)" in owner or "STATE OF ARKANSAS" in owner or "COMMISSIONER" in owner:
        flags.append("🏛️ TAX-CERTIFIED (COSL): Parcel is flagged delinquent/certified to Arkansas Commissioner of State Lands.")
    elif any(w in owner for w in ("ERVINO", "LAND", "INVESTMENT", "PROPERTIES", "TRUST", "SOLUTIONS")):
        flags.append("🏷️ INVESTOR / WHOLESALER OWNED: Verify prior tax/SID status & watch Bid4Assets $600 private-auction fees ($100 BP + $500 closing).")

    # 8. Raw undeveloped pocket check
    if nbr_tot >= 4 and nbr_dev == 0 and imp_val == 0:
        flags.append(f"🌲 UNDEVELOPED POCKET: 0/{nbr_tot} nearby parcels have homes — verify physical gravel road & utilities on satellite.")

    # Compute Underwriting Grade & Recommended Max All-In
    max_allin = round(tot_val * 0.30, 0) if tot_val > 0 else 0
    if is_sliver or (tot_val > 0 and tot_val <= 1000 and imp_val == 0):
        grade = "Grade D (Trap / Avoid)"
        decision = "HARD AVOID — Unbuildable sliver or sub-$1,000 value wiped out by closing fees!"
        max_allin = 0
    elif is_poa_trap and imp_val == 0 and tot_val < 12000:
        grade = "Grade D (POA Carrying-Cost Trap)"
        decision = "AVOID — Annual POA dues erode value faster than flip margin!"
        max_allin = 0
    elif is_flood_wet and imp_val == 0:
        grade = "Grade C (Flood/Wetland Risk)"
        decision = "SPECULATIVE ONLY — Verify buildable upland before bidding."
        max_allin = round(tot_val * 0.15, 0)
    elif tot_val >= 15000 and not is_flood_wet and not is_sliver:
        grade = "Grade A (Strong Equity)"
        decision = f"STRONG CANDIDATE — Target <= ${max_allin:,.0f} all-in (30% of County Value)"
    elif tot_val >= 2500 and (nbr_dev > 0 or imp_val > 0):
        grade = "Grade B (Viable Flip)"
        decision = f"VIABLE FLIP — Keep all-in <= ${max_allin:,.0f} (watch Bid4Assets $600 fees!)"
    elif tot_val >= 2000:
        grade = "Grade C (Marginal / Raw Lot)"
        decision = f"LOW-COST CFD ONLY — Keep all-in <= ${max_allin:,.0f} & verify road/SID"
    else:
        grade = "Grade C (Low Value)"
        decision = "VERIFY VALUE — Thin margin after closing/recording fees"

    rec["risk_flags"] = flags
    rec["grade"] = grade
    rec["bid_decision"] = decision
    rec["rec_max_proxy"] = max_allin
    rec["why_pick"] = " | ".join(flags[:3]) if flags else f"Clean FEMA Zone X parcel (${tot_val:,.0f} County Value; {nbr_dev}/{nbr_tot} nearby developed)."
    return rec


def _build_record_from_feature(feat: Dict[str, Any], enrich_spatial: bool = True) -> Dict[str, Any]:
    a = feat.get("attributes") or {}
    geom = feat.get("geometry") or {}
    rings = geom.get("rings") or []

    lat = lon = None
    dims_ft = ""
    min_side_ft = 999.0
    if rings and rings[0]:
        xs = [p[0] for p in rings[0]]
        ys = [p[1] for p in rings[0]]
        lat = round(sum(ys) / len(ys), 6)
        lon = round(sum(xs) / len(xs), 6)
        w_ft = (max(xs) - min(xs)) * 364000.0 * math.cos(math.radians(lat))
        h_ft = (max(ys) - min(ys)) * 364000.0
        dims_ft = f"~{int(round(w_ft))} ft x {int(round(h_ft))} ft"
        min_side_ft = min(w_ft, h_ft)

    county_raw = str(a.get("county") or "Unknown").strip()
    ck = re.sub(r"[^a-z]", "", county_raw.lower())
    c_meta = AR_COUNTIES_75.get(ck, {})

    apn = str(a.get("parcelid") or "").strip()
    acres_geom = round(float(a.get("Shape__Area") or 0.0) / 4046.86, 3)
    acres_tax = float(a.get("taxarea") or 0.0)
    acres = acres_tax if acres_tax > 0 else acres_geom

    addr = str(a.get("adrlabel") or "").strip()
    if addr in ("0", "None"):
        addr = ""
    city = str(a.get("adrcity") or "").strip()
    zip5 = str(a.get("adrzip5") or "").strip()
    if zip5 in ("0", "None"):
        zip5 = ""
    subd = str(a.get("subdivision") or "").strip()
    legal = re.sub(r"\s+", " ", str(a.get("parcellgl") or "")).strip()
    situs_parts = [p for p in [addr, city, f"AR {zip5}".strip() if zip5 else "AR"] if p]
    situs = ", ".join(situs_parts) if addr or city else f"{county_raw} County, AR (Vacant / Unaddressed)"

    land_val = float(a.get("landvalue") or 0.0)
    imp_val = float(a.get("impvalue") or 0.0)
    tot_val = float(a.get("totalvalue") or 0.0)
    ass_val = float(a.get("assessvalue") or 0.0)

    fema = "Zone X (Unchecked)"
    wetland = "None"
    nbr_info = {"total": 0, "developed": 0, "max_home_val": 0.0, "sample": []}
    if enrich_spatial and lat and lon:
        fema = _query_fema_flood(lat, lon)
        wetland = _query_nwi_wetland(lat, lon)
        nbr_info = _query_neighbors_75m(lat, lon, apn)

    rec = {
        "state": "AR",
        "county": county_raw,
        "county_key": ck,
        "parcel": apn,
        "state_parcel_id": str(a.get("countyid") or apn),
        "owner": str(a.get("ownername") or "N/A").strip(),
        "situs_address": situs,
        "addr_raw": addr,
        "city": city,
        "zip": zip5,
        "subdivision": subd,
        "legal": legal or subd or str(a.get("str") or "See County Assessor"),
        "nbhd": str(a.get("nbhd") or "").strip(),
        "str": str(a.get("str") or "").strip(),
        "tax_district": str(a.get("taxcode") or "").strip(),
        "prop_type": str(a.get("parceltype") or "Real Property").strip(),
        "sourceref": str(a.get("sourceref") or "").strip(),
        "acres": acres,
        "acres_geom": acres_geom,
        "dims_ft": dims_ft,
        "min_side_ft": round(min_side_ft, 1),
        "land_val": land_val,
        "imp_val": imp_val,
        "actual_val": tot_val,
        "assessed_val": ass_val,
        "lat": lat,
        "lon": lon,
        "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={lat},{lon}" if (lat and lon) else "",
        "fema": fema,
        "wetland": wetland,
        "neighbors_total": nbr_info["total"],
        "neighbors_developed": nbr_info["developed"],
        "neighbors_max_home": nbr_info["max_home_val"],
        "neighbors_sample": nbr_info["sample"],
        "collector_phone": c_meta.get("collector_phone", "Check County Collector"),
        "assessor_link": c_meta.get("portal_url", ACT_DATASCOUT_URL),
        "treasurer_link": c_meta.get("collector_url", COSL_SEARCH_URL),
        "cosl_link": COSL_SEARCH_URL,
        "data_source": "Arkansas GIS Office Statewide PARCEL_POLYGON_CAMP + Live FEMA/NWI",
        "is_live_gis_only": True,
    }
    return analyze_arkansas_risks_and_grade(rec)


def search_arkansas_parcel(raw_query: str, county_override: Optional[str] = None, max_results: int = 3) -> List[Dict[str, Any]]:
    """
    Query Arkansas Statewide GIS (all 75 counties) by APN, street address, or owner name.
    Automatically enriches top results with FEMA Flood Zone, USFWS NWI Wetland, and 75m neighbor comps.
    """
    q = str(raw_query or "").strip()
    if not q:
        return []

    county_name = None
    if county_override:
        ck = normalize_ar_county(county_override)
        if ck and ck in AR_COUNTIES_75:
            county_name = AR_COUNTIES_75[ck]["name"]

    # Extract APN if embedded
    apn = extract_arkansas_apn(q)

    # Check if a county/city name is embedded when county_override wasn't supplied
    q_clean = q
    if not county_name:
        for alias in sorted(list(AR_COUNTY_ALIASES.keys()) + list(AR_CITY_ALIASES.keys()), key=len, reverse=True):
            pat = rf"\b{re.escape(alias)}(?:\s+county)?\b"
            if re.search(pat, q_clean, re.I):
                ck_found = normalize_ar_county(alias)
                if ck_found and ck_found in AR_COUNTIES_75:
                    county_name = AR_COUNTIES_75[ck_found]["name"]
                    q_clean = re.sub(pat, " ", q_clean, count=1, flags=re.I).strip(" ,;-")
                    break

    q_clean = re.sub(r"\b(AR|Arkansas)\b", "", q_clean, flags=re.I).strip(" ,;-")
    safe_q = q_clean.replace("'", "''").upper()
    county_clause = f" AND county='{county_name}'" if county_name else ""

    where_clauses: List[str] = []
    if apn:
        safe_apn = apn.replace("'", "''")
        where_clauses.append(f"parcelid='{safe_apn}'{county_clause}")
        where_clauses.append(f"parcelid LIKE '{safe_apn}%'{county_clause}")
        if county_clause:
            where_clauses.append(f"parcelid='{safe_apn}'")
    elif safe_q:
        # Street address search first if digits + street words, else street OR owner OR subdivision
        if re.match(r"^\d+\s+[A-Z]", safe_q):
            where_clauses.append(f"UPPER(adrlabel) LIKE '%{safe_q}%'{county_clause}")
        else:
            where_clauses.append(f"UPPER(adrlabel) LIKE '%{safe_q}%'{county_clause}")
            where_clauses.append(f"UPPER(ownername) LIKE '%{safe_q}%'{county_clause}")
            where_clauses.append(f"UPPER(subdivision) LIKE '%{safe_q}%'{county_clause}")

    feats = []
    for wc in where_clauses:
        try:
            r = requests.get(
                AR_GIS_PARCELS_URL,
                params={
                    "where": wc,
                    "outFields": "*",
                    "outSR": "4326",
                    "returnGeometry": "true",
                    "resultRecordCount": str(max(max_results, 5)),
                    "f": "json",
                },
                timeout=14,
            ).json()
            got = r.get("features", [])
            if got:
                feats = got
                break
        except Exception:
            continue

    if not feats:
        return []

    # Prefer exact county match if multiple hits across counties (e.g. 888-00040-000 in Sharp vs Poinsett)
    if not county_name and len(feats) > 1 and apn:
        # Prefer priority investor counties (Sharp, Van Buren, Jefferson, Phillips, Mississippi, Benton)
        prio_names = {m["name"].lower() for m in AR_PRIORITY_COUNTY_INFO.values()}
        feats.sort(key=lambda f: (0 if str(f["attributes"].get("county", "")).lower() in prio_names else 1))

    results = []
    for idx, feat in enumerate(feats[:max_results]):
        results.append(_build_record_from_feature(feat, enrich_spatial=(idx < 2)))
    return results


def format_arkansas_dossier_html(d: Dict[str, Any]) -> str:
    """Render a rich HTML Telegram dossier for any Arkansas parcel."""
    esc = html.escape
    county = str(d.get("county") or "Unknown").upper()
    apn = esc(str(d.get("parcel") or "N/A"))
    situs = esc(str(d.get("situs_address") or "Vacant / Unaddressed"))
    subd = esc(str(d.get("subdivision") or ""))
    legal = esc(str(d.get("legal") or "N/A"))
    owner = esc(str(d.get("owner") or "N/A"))
    nbhd = esc(str(d.get("nbhd") or ""))
    taxcode = esc(str(d.get("tax_district") or "N/A"))
    deed_ref = esc(str(d.get("sourceref") or "N/A"))
    dims = esc(str(d.get("dims_ft") or "N/A"))
    acres = float(d.get("acres") or 0.0)

    tot_val = float(d.get("actual_val") or 0.0)
    land_val = float(d.get("land_val") or 0.0)
    imp_val = float(d.get("imp_val") or 0.0)
    ass_val = float(d.get("assessed_val") or 0.0)
    max_allin = float(d.get("rec_max_proxy") or 0.0)

    fema = esc(str(d.get("fema") or "Unknown"))
    wetland = esc(str(d.get("wetland") or "None"))
    nbr_dev = int(d.get("neighbors_developed") or 0)
    nbr_tot = int(d.get("neighbors_total") or 0)
    nbr_max = float(d.get("neighbors_max_home") or 0.0)

    grade = str(d.get("grade") or "Unrated")
    decision = esc(str(d.get("bid_decision") or ""))
    badge = "🟢" if "Grade A" in grade else ("🟡" if "Grade B" in grade else ("🟠" if "Grade C" in grade else "🔴"))

    phone = esc(str(d.get("collector_phone") or "Check County"))
    gmaps = d.get("google_maps_url") or ""
    portal = d.get("assessor_link") or ACT_DATASCOUT_URL
    treas = d.get("treasurer_link") or COSL_SEARCH_URL

    lines = [
        f"💎 <b>{county} COUNTY, AR — LIVE ARKANSAS GIS &amp; RISK DOSSIER</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"🏷️ <b>APN / Parcel ID:</b> <code>{apn}</code> (Tax Code: <code>{taxcode}</code>)",
        f"{badge} <b>Underwriting Grade:</b> <b>{esc(grade)}</b>",
        f"🎯 <b>Verdict:</b> {decision}",
        "",
        f"📍 <b>Location:</b> <code>{situs}</code>",
    ]
    if subd:
        lines.append(f"🏘️ <b>Subdivision / Nbhd:</b> {subd}" + (f" (<code>{nbhd}</code>)" if nbhd else ""))
    elif nbhd:
        lines.append(f"🏘️ <b>Neighborhood Code:</b> <code>{nbhd}</code>")
    lines.extend([
        f"📐 <b>Size &amp; Shape:</b> <b>{acres:.3f} Acres</b> ({dims})",
        f"👤 <b>Owner (County GIS):</b> <code>{owner}</code> (Deed Ref: <code>{deed_ref}</code>)",
        f"📜 <b>Legal:</b> <code>{legal[:220]}</code>",
        "",
        "💰 <b>LIVE COUNTY VALUATION &amp; FLIP MATH:</b>",
        f"• <b>County Market Value:</b> <b>${tot_val:,.0f}</b> (Land: ${land_val:,.0f} | Imps: ${imp_val:,.0f})",
        f"• <b>Assessed Value:</b> <code>${ass_val:,.0f}</code>",
        f"• <b>Suggested Max All-In (30% Rule):</b> <b>${max_allin:,.0f}</b>",
        f"• <b>Bid4Assets Private-Fee Check:</b> <i>$1 bid + $100 min BP + $500 seller fee = <b>$601</b> min outlay!</i>",
        "",
        "🛰️ <b>LIVE SPATIAL &amp; NEIGHBORHOOD INTELLIGENCE:</b>",
        f"• <b>FEMA Flood Zone:</b> <b>{fema}</b>",
        f"• <b>USFWS Wetlands:</b> <b>{wetland}</b>",
        f"• <b>Nearby Houses (&lt;=75m):</b> <b>{nbr_dev} / {nbr_tot}</b> developed" + (f" (Neighbor homes up to <b>${nbr_max:,.0f}</b>)" if nbr_max > 0 else ""),
    ])

    flags = d.get("risk_flags") or []
    if flags:
        lines.append("")
        lines.append("⚠️ <b>ARKANSAS DUE DILIGENCE &amp; TRAP ALERTS:</b>")
        for fl in flags[:5]:
            lines.append(f"• {esc(fl)}")

    lines.extend([
        "",
        f"☎️ <b>{county.title()} County Collector:</b> <code>{phone}</code>",
        f"🔗 <a href=\"{esc(portal)}\">ACT DataScout</a> | <a href=\"{esc(treas)}\">County Collector</a> | <a href=\"{esc(COSL_SEARCH_URL)}\">AR COSL Tax Deeds</a>",
    ])
    if gmaps:
        lines.append(f"📍 <a href=\"{esc(gmaps)}\">Open Google Maps Satellite Pin</a>")

    try:
        from title_search_engine import analyze_nationwide_title, format_compact_checklist_telegram_html
        ar_apn = str(d.get("parcel") or d.get("apn") or "").strip()
        ts_ar = analyze_nationwide_title(d)
        lines.append("")
        lines.append(format_compact_checklist_telegram_html(ts_ar, q_hint=ar_apn))
    except Exception:
        pass

    return "\n".join(lines)


def format_arkansas_county_card_html(county_key: str) -> str:
    """Render an Arkansas county quick-reference & command card."""
    ck = normalize_ar_county(county_key) or county_key
    m = AR_COUNTIES_75.get(ck)
    if not m:
        return f"❌ Arkansas county <code>{html.escape(str(county_key))}</code> not recognized. Send <code>/ar</code> for overview."
    esc = html.escape
    cmd_hint = f"/{ck}" if ck in AR_STANDALONE_SLASH_COUNTIES else f"/ar {m['name']}"
    lines = [
        f"💎 <b>{esc(m['name'].upper())} COUNTY, ARKANSAS — TAX DEED &amp; GIS CARD</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>Region:</b> {esc(m['region'])}",
        "📡 <b>Data Feed:</b> 🟢 <b>LIVE Statewide Arkansas GIS API + FEMA NFHL + USFWS NWI</b>",
        f"☎️ <b>Tax Collector Phone:</b> <code>{esc(m['collector_phone'])}</code>",
        f"⚠️ <b>Local Risk Profile:</b> {esc(m['risk_profile'])}",
        "",
        "📜 <b>ARKANSAS STATUTORY TAX DEED RULES (COSL):</b>",
        "• <b>Post-Sale Redemption:</b> <b>0 Days</b> (eliminated July 1, 2023 — all COSL sales final)",
        "• <b>Deed Issued:</b> State Limited Warranty Deed (Quiet Title still needed for title insurance)",
        "• <b>Surviving Liens:</b> Special Improvement Districts (SIDs), city mowing/demo liens &amp; future POA dues survive!",
        "• <b>LLC Licensing:</b> <code>Ark. Code § 17-42-104</code> exempts LLCs buying/selling own property (no RE license required).",
        "",
        "💡 <b>Query Live Right Now:</b>",
        f"• <code>{esc(cmd_hint)} &lt;APN&gt;</code> (or paste any AR APN like <code>930-22597-000</code> directly!)",
        f"• <code>{esc(cmd_hint)} &lt;Street or Owner&gt;</code>",
        "",
        f"🔗 <a href=\"{esc(m['collector_url'])}\">County Collector</a> | <a href=\"{esc(m['portal_url'])}\">ACT DataScout</a> | <a href=\"{esc(COSL_SEARCH_URL)}\">AR COSL Portal</a>",
    ]
    return "\n".join(lines)


def format_arkansas_overview_html() -> str:
    """Render the master /ar Arkansas 75-County Statewide overview."""
    lines = [
        "💎 <b>ARKANSAS 75-COUNTY LIVE GIS &amp; TAX DEED ENGINE</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "🟢 <b>Live Statewide Coverage:</b> <b>ALL 75 Arkansas Counties</b> via official <code>gis.arkansas.gov</code> + live <b>FEMA Flood</b> + <b>USFWS Wetlands</b> + <b>75m Neighbor Comps</b> + <b>Auto Trap Detection</b>!",
        "",
        "📜 <b>ARKANSAS COSL &amp; BID4ASSETS RULES:</b>",
        "• <b>Tax Deed State:</b> Zero post-sale redemption on COSL sales (effective July 2023).",
        "• <b>Auto-Caught Traps:</b> Narrow unbuildable slivers (&lt;35 ft), Fairfield Bay POA ($48–$58/mo), Cherokee Village/Horseshoe Bend SID arrears, Pine Bluff/West Helena/Blytheville mowing &amp; demo liens, and Bid4Assets $600 private-auction fees!",
        "• <b>LLC Owner Exemption:</b> <code>Ark. Code § 17-42-104</code> — no RE license required for your LLC.",
        "",
        "🏛️ <b>PRIORITY INVESTOR COUNTIES (Direct Commands):</b>",
        "• <code>/sharp</code> — Cherokee Village / Horseshoe Bend (870-994-7334)",
        "• <code>/vanburen</code> — Fairfield Bay / Greers Ferry (501-745-8550)",
        "• <code>/jefferson</code> — Pine Bluff / Watson Chapel (870-541-5313)",
        "• <code>/phillips</code> — West Helena / Helena (870-338-5535)",
        "• <code>/mississippi</code> — Blytheville / Osceola (870-763-6841)",
        "• <code>/benton</code> | <code>/garland</code> | <code>/cleburne</code> | <code>/izard</code> | <code>/craighead</code> | <code>/faulkner</code> | <code>/baxter</code>",
        "• <i>Any of all 75 counties via</i> <code>/ar &lt;County&gt; &lt;Query&gt;</code> (e.g. <code>/ar Fulton ...</code>, <code>/ar Pulaski ...</code>)",
        "",
        "💡 <b>Instant Auto-Routing Examples (Just Paste the APN!):</b>",
        "• <code>930-22597-000</code> (Pine Bluff, Jefferson Co)",
        "• <code>888-00040-000</code> (Cherokee Village Area, Sharp Co)",
        "• <code>4400-08110-0000</code> (Fairfield Bay, Van Buren Co)",
        "• <code>703-03891-000</code> (West Helena, Phillips Co)",
        "• <code>305-04011-000</code> (Blytheville, Mississippi Co)",
        "• <code>/ar Ervino</code> (Inspect wholesaler holdings!)",
    ]
    return "\n".join(lines)
