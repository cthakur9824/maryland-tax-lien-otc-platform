"""
50-State Nationwide Real Estate & Tax Sale Intelligence Engine
Covers ALL 50 U.S. States + DC (3,143 Counties) categorized cleanly into the 4 Statutory Tax Sale Regimes:
  1. Tax Lien States       (/liens)      - 15 States + DC
  2. Pure Tax Deed States  (/deeds)      - 18 States
  3. Redeemable Deed States (/redeemable) - 8 States
  4. Hybrid States         (/hybrid)     - 9 States

Live Free Data Layers (Zero API Key Required):
  - 7 New Verified Live Statewide Parcel GIS APIs:
      * NC OneMap (100 counties - owner, mailing, values, acres, comps)
      * WI Statewide Parcels DB (72 counties - owner, mailing, est. FMV, acres, comps)
      * NJ NJGIN Cadastral (21 counties - owner, mailing, REAL SALE_PRICE, LAST_YR_TX, comps!)
      * MN MnGeo PRISM (87 counties - EMV land/bldg/total, use class, acres, comps)
      * IN IndianaMap (92 counties - state parcel ID, address, class, polygon)
      * WV Parcels (55 counties - owner, mailing, legal, acres, polygon)
      * VA VGIN Parcels (133 counties/cities - APN, locality, polygon acres)
  - Combined with existing MD (24), AR (75), IL (31), CO (19+) = 11 States / 700+ Counties LIVE Free Parcel APIs!
  - Universal All-3,143-County Live Geocoder (U.S. Census Geocoder + Nominatim fallback)
  - Live Nationwide FEMA NFHL Flood Zone & USFWS NWI Wetlands (all 50 states)
  - Plug-and-Play REALIE_API_KEY hook for nationwide 180M+ parcel & recorded deed comp enrichment
"""

import os
import re
import html
import math
import base64
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple
import requests

# ==============================================================================
# 1. ALL 50 U.S. STATES + DC STATUTORY TAX SALE REGISTRY (3,143 COUNTIES)
# ==============================================================================
# Regimes:
#   "tax_lien"        -> Tax Lien Certificate States (15 + DC)
#   "tax_deed"        -> Pure Tax Deed States (18)
#   "redeemable_deed" -> Redeemable Tax Deed States (8)
#   "hybrid"          -> Hybrid / Dual-System States (9)
#
# Disclosure:
#   True  -> Public sale price disclosure (38 states + DC)
#   False -> Non-Disclosure states (12: AK, ID, KS, LA, MS, MO, MT, NM, ND, TX, UT, WY)

REGIME_META = {
    "tax_lien": {
        "label": "Tax Lien States",
        "emoji": "🟢",
        "short": "Tax Lien",
        "command": "/liens",
        "tagline": "Buy delinquent tax certificates for statutory interest (6%–24%/yr) or foreclose if unredeemed.",
    },
    "tax_deed": {
        "label": "Pure Tax Deed States",
        "emoji": "🔵",
        "short": "Pure Tax Deed",
        "command": "/deeds",
        "tagline": "Bid directly for property ownership at auction — zero or short post-sale redemption; budget for Quiet Title.",
    },
    "redeemable_deed": {
        "label": "Redeemable Tax Deed States",
        "emoji": "🟣",
        "short": "Redeemable Deed",
        "command": "/redeemable",
        "tagline": "Dual upside: collect massive flat redemption penalty (12%–50%) OR keep deed equity. Never rehab during redemption!",
    },
    "hybrid": {
        "label": "Hybrid / Dual-System States",
        "emoji": "🟡",
        "short": "Hybrid",
        "command": "/hybrid",
        "tagline": "Mix of Tax Liens, Tax Deeds, Upset/Judicial Sales, or Redeemable Deeds depending on county or sale round.",
    },
}

US_STATES_50: Dict[str, Dict[str, Any]] = {
    "AL": {
        "code": "AL", "name": "Alabama", "fips": "01", "counties": 67,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "12% Interest (Liens) / 8%–12% (Redeemable)",
        "redemption_period": "3 Years (Tax Lien & Tax Deed Redemption)",
        "bidding_method": "Bid-down interest (Tax Lien counties) / Premium Bid (Tax Deed counties)",
        "platforms": "GovEase, County Probate/Revenue Commissioners, AL DOR Tax Delinquent",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Most counties shifted from redeemable deeds to Act 2018-577 Tax Lien auctions via GovEase. State-held delinquent properties available via AL DOR online.",
        "quiet_title": "3-year statutory redemption + Quiet Title / Ejectment action required for insurable title.",
        "sos_url": "https://arc-sos.state.al.us/CGI/CORPNAME.MBR/INPUT",
    },
    "AK": {
        "code": "AK", "name": "Alaska", "fips": "02", "counties": 30,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Direct Foreclosed Deed)",
        "redemption_period": "None post-auction (1-yr pre-deed / repurchase window in some boroughs)",
        "bidding_method": "Premium / Sealed Bid",
        "platforms": "Borough / Municipal Treasurer Auctions (Mat-Su, Fairbanks, Kenai, Anchorage)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Borough-level sales with remote acreage; verify road access, wetlands, and permafrost before bidding.",
        "quiet_title": "Quiet Title recommended for resale with title insurance; check Native allotment/federal easements.",
        "sos_url": "https://www.commerce.alaska.gov/cbp/main/search/entities",
    },
    "AZ": {
        "code": "AZ", "name": "Arizona", "fips": "04", "counties": 15,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "16% Max Simple Interest",
        "redemption_period": "3 Years",
        "bidding_method": "Bid-down interest (16% down to 0%–1%)",
        "platforms": "RealAuction, ZeusAuction, County Treasurer OTC",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Highly liquid online February auctions (Maricopa, Pima, Pinal, Mohave). Unsold liens go Over-The-Counter (OTC) at full 16% interest!",
        "quiet_title": "Judicial foreclosure after 3 years (A.R.S. § 42-18201) delivers clean Treasurer's Deed.",
        "sos_url": "https://ecorp.azcc.gov/EntitySearch/Index",
    },
    "AR": {
        "code": "AR", "name": "Arkansas", "fips": "05", "counties": 75,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct COSL Limited Warranty Deed)",
        "redemption_period": "0 Days Post-Sale (Effective July 2023!)",
        "bidding_method": "Premium Bidding (COSL Auctions & Post-Auction Direct Purchase)",
        "platforms": "Arkansas COSL (cosl.org), Bid4Assets Private Resales",
        "gis_tier": "live_specialized",
        "key_notes": "ALL 75 Counties LIVE in bot (/ar)! 0-day post-sale redemption, but check resort POA/SID traps (Fairfield Bay, Cherokee Village, Horseshoe Bend) & city mowing liens.",
        "quiet_title": "COSL issues Limited Warranty Deed; Quiet Title (~$2.5k–$3.5k) or Tax Title Services needed for standard title insurance.",
        "sos_url": "https://www.ark.org/corp-search/index.php",
    },
    "CA": {
        "code": "CA", "name": "California", "fips": "06", "counties": 58,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct Tax Deed)",
        "redemption_period": "None (5-year pre-auction delinquency)",
        "bidding_method": "Premium Bidding",
        "platforms": "Bid4Assets, RealAuction, Grant Street Group (County Treasurer-Tax Collector)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "High equity opportunities but strict 1-year challenge window under Rev & Tax Code § 3725; verify Mello-Roos, HOA super-liens, and coastal/desert zoning.",
        "quiet_title": "Quiet Title or 1-year statutory wait + specialized tax title certification (Tax Title Services).",
        "sos_url": "https://bizfileonline.sos.ca.gov/search/business",
    },
    "CO": {
        "code": "CO", "name": "Colorado", "fips": "08", "counties": 64,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "Fed Discount + 9% (~12%–15%/yr)",
        "redemption_period": "3 Years",
        "bidding_method": "Premium Bidding (Premium earns 0% interest & is NOT refunded!)",
        "platforms": "RealAuction, ZeusAuction, County Treasurer (TylerHost LIVE in bot)",
        "gis_tier": "live_specialized",
        "key_notes": "Conejos, Gilpin & Gunnison County LIVE in bot! Watch for severed mineral traps & 2024 HB24-1056 post-Tyler public-auction requirement for Treasurer's Deeds.",
        "quiet_title": "Treasurer's Deed application after 36 months now triggers public equity auction (HB24-1056); Quiet Title clears marketable title.",
        "sos_url": "https://www.sos.state.co.us/biz/BusinessEntityCriteriaExt.do",
    },
    "CT": {
        "code": "CT", "name": "Connecticut", "fips": "09", "counties": 8,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "18% Annual (1.5%/month)",
        "redemption_period": "6 Months",
        "bidding_method": "Premium Bidding",
        "platforms": "Municipal Tax Collector Auctions (cttaxsales.com / Pullman & Comley) — ALL 169 Towns LIVE GIS!",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 169 Towns LIVE via 2026 CT GIS Office CAMA & Parcel Layer (real Sale_Price deed comps + SmartMLS M:B:L codes like EWIN M:112 B:16 L:11)! Fast 6-month redemption at 1.5%/mo. Watch municipal water/sewer & condo super-liens.",
        "quiet_title": "Tax Collector's Deed vests automatically after 6 months if unredeemed; Quiet Title clears title insurance.",
        "sos_url": "https://service.ct.gov/business/s/onlinebusinesssearch",
    },
    "DE": {
        "code": "DE", "name": "Delaware", "fips": "10", "counties": 3,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "15%–20% Flat Penalty (County-specific)",
        "redemption_period": "60 Days (New Castle/Kent) – 1 Year (Sussex)",
        "bidding_method": "Premium Bidding",
        "platforms": "County Sheriff Monition Sales (New Castle, Kent, Sussex)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Only 3 counties! Ultra-short 60-day redemption in New Castle/Kent (15%–20% penalty!). Check municipal monition/code liens before bidding.",
        "quiet_title": "Court-confirmed Sheriff's Deed after monition sale delivers strong title; verify title insurer sign-off.",
        "sos_url": "https://icis.corp.delaware.gov/Ecorp/EntitySearch/NameSearch.aspx",
    },
    "DC": {
        "code": "DC", "name": "District of Columbia", "fips": "11", "counties": 1,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "18% Annual (1.5%/month)",
        "redemption_period": "6 Months",
        "bidding_method": "High-Bid Premium (Surplus earns 0%)",
        "platforms": "DC Office of Tax and Revenue (OTR) Annual Tax Sale",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "High-value urban market with 6-month redemption & 18%/yr interest; institutional competition pushes premiums high.",
        "quiet_title": "Judicial foreclosure in DC Superior Court after 6 months delivers fee-simple deed.",
        "sos_url": "https://corponline.dcra.dc.gov/",
    },
    "FL": {
        "code": "FL", "name": "Florida", "fips": "12", "counties": 67,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "18% Max (Mandatory 5% Minimum Floor!)",
        "redemption_period": "2 Years (Then Investor files Tax Deed Application)",
        "bidding_method": "Bid-down interest (18% down to 0.25%) + Subsequent Tax Deed Auction",
        "platforms": "RealAuction, Grant Street Group (LienHub / DeedAuction)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "MASSIVE 5% FLOOR RULE: Even if you bid 0.25% interest, FL statutes guarantee a flat 5% minimum penalty on redemption! Unsold liens available OTC on LienHub.",
        "quiet_title": "Tax Deed Sale after 2 years via Clerk of Court; Quiet Title (~$2.5k–$3.5k) clears title insurance (verify municipal code liens which can survive!).",
        "sos_url": "https://search.sunbiz.org/Inquiry/CorporationSearch/ByName",
    },
    "GA": {
        "code": "GA", "name": "Georgia", "fips": "13", "counties": 159,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "20% Flat Penalty (Yr 1) + 10%/yr thereafter",
        "redemption_period": "12 Months (Until Barment Completed)",
        "bidding_method": "Premium Bidding (Courthouse Steps — 1st Tuesday monthly)",
        "platforms": "County Sheriff / Tax Commissioner Courthouse Auctions (159 counties!)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "20% flat penalty in Year 1 EVEN IF REDEEMED ON DAY 2! Never spend money on rehab before serving statutory Notice of Foreclosure of Right to Redeem ('Barment').",
        "quiet_title": "After 12 months, serve Barment notice (45-day window), then file Quiet Title to unlock full marketable title.",
        "sos_url": "https://ecorp.sos.ga.gov/BusinessSearch",
    },
    "HI": {
        "code": "HI", "name": "Hawaii", "fips": "15", "counties": 5,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "12% Penalty",
        "redemption_period": "1 Year",
        "bidding_method": "Premium Bidding",
        "platforms": "County Director of Finance Auctions (Honolulu, Maui, Hawaii, Kauai)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Rare inventory, high property values, 1-year redemption at 12% penalty. Verify lava zone (Big Island), leasehold vs. fee simple, and water/cesspool rules.",
        "quiet_title": "Quiet Title required after 1-year redemption expiration for title insurance.",
        "sos_url": "https://hbe.ehawaii.gov/documents/search.html",
    },
    "ID": {
        "code": "ID", "name": "Idaho", "fips": "16", "counties": 44,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Direct County Tax Deed)",
        "redemption_period": "None post-auction (3-yr delinquency pre-auction)",
        "bidding_method": "Premium Bidding",
        "platforms": "County Commissioners / Treasurer Public Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. County takes deed after 3-year delinquency and auctions surplus; watch for rural access, water rights, and septic feasibility.",
        "quiet_title": "Quiet Title action needed for marketable title insurance.",
        "sos_url": "https://sosbiz.idaho.gov/search/business",
    },
    "IL": {
        "code": "IL", "name": "Illinois", "fips": "17", "counties": 102,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "9% per 6 mos (18%/yr Max — P.A. 103-0555)",
        "redemption_period": "2.5 Yrs (Res 1-6u) / 2 Yrs (Vacant) / 6 Mos (Comm)",
        "bidding_method": "Bid-down penalty (9% down to 0%) — $0 Non-Refundable Premium!",
        "platforms": "County Treasurer Online/Live Sales + ILTaxSale Trustee OTC (31 Counties LIVE in bot!)",
        "gis_tier": "live_specialized",
        "key_notes": "31 Priority Counties (22 Live APIs) LIVE in bot (/il)! P.A. 103-0555 cut max bid rate from 18%/6mo to 9%/6mo (18%/yr). Subsequent taxes earn 12%/yr.",
        "quiet_title": "Judicial Tax Deed petition in Circuit Court delivers court-ordered deed (verify strict statutory notice compliance under 35 ILCS 200/22).",
        "sos_url": "https://apps.ilsos.gov/businessentitysearch/",
    },
    "IN": {
        "code": "IN", "name": "Indiana", "fips": "18", "counties": 92,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "10% (0–6 mo) / 15% (6–12 mo) + 5% on Overbid",
        "redemption_period": "1 Year (Tax Sale) / 120 Days (Commissioners' Certificate Sale!)",
        "bidding_method": "Premium Bidding (Overbid earns 5%/yr)",
        "platforms": "SRI Services (sriservices.com), ZeusAuction, County Auditor (ALL 92 Counties LIVE GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 92 Counties LIVE via IndianaMap GIS! Unsold fall liens drop to Commissioners' Certificate Sale with tiny minimum bids and 120-day redemption!",
        "quiet_title": "Court-petitioned Tax Deed after redemption + Quiet Title clears title insurance; strict 4.5 & 4.6 notice rules.",
        "sos_url": "https://bsd.sos.in.gov/publicbusinesssearch",
    },
    "IA": {
        "code": "IA", "name": "Iowa", "fips": "19", "counties": 99,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "24% Annual (2%/month!)",
        "redemption_period": "1 Year 9 Months (Regular) / 9 Mos (Public Nuisance)",
        "bidding_method": "Bid-down % undivided interest (or Rotational/Random selection)",
        "platforms": "IowaTaxAuction, GovEase, County Treasurer Online (June annual sales)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "One of the highest statutory interest rates in the U.S. (2%/month = 24%/yr!). Watch for institutional registration limits & never bid down undivided % below 100% unless pure yield play.",
        "quiet_title": "90-day Notice of Expiration of Right of Redemption → County Treasurer's Deed → Quiet Title.",
        "sos_url": "https://sos.iowa.gov/search/business/search.aspx",
    },
    "KS": {
        "code": "KS", "name": "Kansas", "fips": "20", "counties": 105,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Judicial Sheriff Tax Deed)",
        "redemption_period": "None post-sale (Judicial foreclosure pre-sale)",
        "bidding_method": "Premium Bidding",
        "platforms": "County Sheriff / District Court Judicial Tax Foreclosure Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Judicial foreclosure sales generally wipe out mortgages cleanly; verify special assessments and delinquent city weed/demo liens.",
        "quiet_title": "Sheriff's Deed issued through court order; 1-year challenge window before standard title insurance.",
        "sos_url": "https://www.kansas.gov/bess/flow/main?execution=e1s1",
    },
    "KY": {
        "code": "KY", "name": "Kentucky", "fips": "21", "counties": 120,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "12% Interest + 10% Statutory Penalty + Admin Fees",
        "redemption_period": "1 Year (Before Foreclosure Filing)",
        "bidding_method": "Priority / Lottery (County Clerk Sale of Certificates of Delinquency)",
        "platforms": "County Clerk Priority/Lottery Sales (120 counties)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Lottery/priority registration required in advance; strong 12% interest + attorney/admin fees recoverable on redemption.",
        "quiet_title": "Judicial foreclosure lawsuit after 1 year results in Master Commissioner's Deed.",
        "sos_url": "https://web.sos.ky.gov/ftsearch/",
    },
    "LA": {
        "code": "LA", "name": "Louisiana", "fips": "22", "counties": 64,
        "regime": "hybrid", "disclosure": False,
        "statutory_rate": "12% Interest (1%/mo) + 5% Flat Penalty",
        "redemption_period": "3 Years (18 Mos Blighted) — 2026 Constitutional Lien Reform",
        "bidding_method": "Bid-down % / CivicSource Adjudicated Property Auctions",
        "platforms": "CivicSource (civicsource.com), Parish Sheriff Tax Sales (64 Parishes)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state (partial). Transitioning to modern tax lien auction rules under Act 774 / Const. Amend. CivicSource provides title-insured adjudicated deed auctions!",
        "quiet_title": "CivicSource auctions often include title insurance; otherwise file Monition / Quiet Title after 3 years.",
        "sos_url": "https://coraweb.sos.la.gov/CommercialSearch/CommercialSearch.aspx",
    },
    "ME": {
        "code": "ME", "name": "Maine", "fips": "23", "counties": 16,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Municipal Tax-Acquired Property Sales)",
        "redemption_period": "None post-sale (18-mo automatic lien mortgage pre-sale)",
        "bidding_method": "Sealed Bid / Public Auction (Post-Tyler Surplus Return Rules)",
        "platforms": "Town Manager / Municipal Auctions (480+ towns & cities)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Automatic municipal foreclosure after 18 months; post-Tyler v. Hennepin reforms require towns to return surplus equity via brokered/public sales.",
        "quiet_title": "Municipal Quitclaim Deed — Quiet Title action strongly recommended for title insurance.",
        "sos_url": "https://icrs.informe.org/nei-sos-icrs/ICRS?MainPage=x",
    },
    "MD": {
        "code": "MD", "name": "Maryland", "fips": "24", "counties": 24,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "6%–24% County-Specific (Baltimore City 18%, Anne Arundel 12%)",
        "redemption_period": "6 Months (Shortest Major Tax Lien State!)",
        "bidding_method": "High-Bid Premium (Excess over 40% assessed value gets 0% interest)",
        "platforms": "RealAuction, BidBaltimore, County OTC Lists (ALL 24 Counties LIVE SDAT + Recorded Comps!)",
        "gis_tier": "live_specialized",
        "key_notes": "ALL 24 Jurisdictions LIVE with SDAT + Real Recorded Deed Comps + OTC Sync + Title Engine! Watch High-Bid Premium threshold & Owner-Occupied 9-month rule.",
        "quiet_title": "Judicial Foreclosure of Right of Redemption in Circuit Court delivers clean fee-simple title!",
        "sos_url": "https://egov.maryland.gov/BusinessExpress/EntitySearch",
    },
    "MA": {
        "code": "MA", "name": "Massachusetts", "fips": "25", "counties": 14,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "16% Interest",
        "redemption_period": "6 Months – 1 Year (Until Land Court Decree)",
        "bidding_method": "Municipal Tax Title Assignment / Auction",
        "platforms": "Municipal Treasurer Sales (351 Cities/Towns)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "High 16% interest; 2024 post-Tyler reform requires surplus equity return & payment plan options before Land Court foreclosure.",
        "quiet_title": "Land Court Decree of Foreclosure produces rock-solid insurable title (expensive legal ~$4k–$8k).",
        "sos_url": "https://corp.sec.state.ma.us/CorpWeb/CorpSearch/CorpSearch.aspx",
    },
    "MI": {
        "code": "MI", "name": "Michigan", "fips": "26", "counties": 83,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct Foreclosed Tax Deed)",
        "redemption_period": "None (Judicial foreclosure finalized March 31 pre-sale)",
        "bidding_method": "Premium Bidding (Aug Minimum-Bid Sale → Oct No-Reserve / Post-Tyler Rules)",
        "platforms": "Tax-Sale.info (Title Check), Wayne County Treasurer, Bid4Assets",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Huge inventory (Detroit/Wayne + 82 counties) via Tax-Sale.info. Always verify summer/winter current-year taxes & blight/water bills.",
        "quiet_title": "Court-foreclosed deed; Quiet Title (~$2.5k) or Title Check certification clears title insurance.",
        "sos_url": "https://cofs.lara.state.mi.us/SearchApi/Search/Search",
    },
    "MN": {
        "code": "MN", "name": "Minnesota", "fips": "27", "counties": 87,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (State Tax-Forfeited Land Deed)",
        "redemption_period": "None post-auction (Post-Tyler Repurchase / Surplus Rules)",
        "bidding_method": "Public Auction / PublicSurplus / Sealed Bid",
        "platforms": "PublicSurplus, County Land Commissioner / Auditor-Treasurer (ALL 87 Counties LIVE PRISM GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 87 Counties LIVE via MnGeo PRISM GIS! Watch for post-Tyler 2024 MN reforms (surplus return) & verify special assessments (water/sewer) that may be re-assessed!",
        "quiet_title": "State Deed from MN Dept of Revenue; Quiet Title or Examiner of Titles proceeding clears title insurance.",
        "sos_url": "https://mblsportal.sos.state.mn.us/Business/Search",
    },
    "MS": {
        "code": "MS", "name": "Mississippi", "fips": "28", "counties": 82,
        "regime": "tax_lien", "disclosure": False,
        "statutory_rate": "18% Annual (1.5%/month!)",
        "redemption_period": "2 Years",
        "bidding_method": "Premium Bidding (Online via GovEase — August Annual Sales)",
        "platforms": "GovEase (govease.com), MS Secretary of State Tax-Forfeited Lands",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Strong 1.5%/mo statutory interest + cheap Secretary of State tax-forfeited OTC land patents!",
        "quiet_title": "Chancery Clerk Tax Deed after 2 years; Quiet Title action required for marketable title insurance.",
        "sos_url": "https://corp.sos.ms.gov/corp/portal/c/page/corpBusinessIdSearch/portal.aspx",
    },
    "MO": {
        "code": "MO", "name": "Missouri", "fips": "29", "counties": 115,
        "regime": "hybrid", "disclosure": False,
        "statutory_rate": "10% Annual Interest (1st/2nd Sale)",
        "redemption_period": "1 Year (1st/2nd Sale) | 90 Days (3rd Sale) | 0 Days (Post-3rd OTC!)",
        "bidding_method": "Premium Bidding (4th Monday in August)",
        "platforms": "County Collector Courthouse Auctions & Post-3rd Offering OTC Lists",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. 1st & 2nd offerings have 1-yr redemption; 3rd offering drops to 90 days; Post-3rd Offering OTC deeds convey immediately with NO redemption!",
        "quiet_title": "Collector's Deed requires Quiet Title (~$2.5k–$3.5k) for title insurance; strict certified-mail & title-search notice rules on 1st/2nd sales.",
        "sos_url": "https://bsd.sos.mo.gov/BusinessEntity/BESearch.aspx",
    },
    "MT": {
        "code": "MT", "name": "Montana", "fips": "30", "counties": 56,
        "regime": "tax_lien", "disclosure": False,
        "statutory_rate": "10% Interest + 2% Penalty",
        "redemption_period": "3 Years (2 Years for Dilapidated/Vacant)",
        "bidding_method": "Assignment / County Treasurer Tax Lien Attachment",
        "platforms": "County Treasurer Tax Lien Assignments",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Under revised MT law, counties attach liens and sell assignments; post-Tyler auction process applies when requesting Tax Deed.",
        "quiet_title": "Tax Deed via County Treasurer auction + Quiet Title for title insurance.",
        "sos_url": "https://biz.sosmt.gov/search/business",
    },
    "NE": {
        "code": "NE", "name": "Nebraska", "fips": "31", "counties": 93,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "14% Annual Interest",
        "redemption_period": "3 Years",
        "bidding_method": "Round-Robin / Random Selection (1st Monday in March)",
        "platforms": "County Treasurer Live/Online Round-Robin (zeusauction / local)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Consistent 14% interest! Post-Tyler LB727 reform updated Treasurer's Deed process so excess equity is protected via judicial/auction mechanisms.",
        "quiet_title": "Judicial foreclosure or Treasurer's Deed after 3 years + Quiet Title.",
        "sos_url": "https://www.nebraska.gov/sos/corp/corpsearch.cgi",
    },
    "NV": {
        "code": "NV", "name": "Nevada", "fips": "32", "counties": 17,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct County Tax Deed)",
        "redemption_period": "None (2-year statutory challenge window)",
        "bidding_method": "Premium Bidding",
        "platforms": "Bid4Assets (Clark/Las Vegas, Washoe/Reno, Nye, Elko, Lyon)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Very popular online Bid4Assets land market (Elko, Nye, Humboldt, Clark). Always verify legal road access, water haul/well depth, and HOA super-liens in Las Vegas!",
        "quiet_title": "2-year statute of limitations (NRS 361.600) or Quiet Title / Tax Title Services for immediate resale with title insurance.",
        "sos_url": "https://esos.nv.gov/EntitySearch/OnlineEntitySearch",
    },
    "NH": {
        "code": "NH", "name": "New Hampshire", "fips": "33", "counties": 10,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "14% Pre-Deed / N/A Post-Auction",
        "redemption_period": "None post-auction (2-yr pre-deed municipal lien)",
        "bidding_method": "Municipal Sealed Bid / Public Auction",
        "platforms": "Town / City Tax Collector Auctions (St. Jean Auctioneers, municipal sites)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Towns take Tax Collector's Deed after 2 years and auction surplus properties; strict surplus return statutes apply.",
        "quiet_title": "Municipal Quitclaim Deed — budget for Quiet Title before retail exit.",
        "sos_url": "https://quickstart.sos.nh.gov/online/BusinessInquire",
    },
    "NJ": {
        "code": "NJ", "name": "New Jersey", "fips": "34", "counties": 21,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "18% Max (8% on 1st $1,500) + 2%–6% Year-End Penalty",
        "redemption_period": "2 Years (Municipal Liens: 6 Mos)",
        "bidding_method": "Bid-down interest (18% → 0%) then High-Bid Premium",
        "platforms": "RealAuction (NJTaxLienInvestor.com), 564 Municipal Tax Collectors (ALL 21 Counties LIVE GIS + SALE_PRICE!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 21 Counties LIVE via NJGIN Cadastral WITH REAL RECORDED SALE_PRICE & LAST_YR_TX! Yield comes from paying subsequent quarterly taxes at 18%!",
        "quiet_title": "Judicial Foreclosure in NJ Superior Court (2024 post-Tyler sheriff-sale option added for equity protection).",
        "sos_url": "https://www.njportal.com/DOR/BusinessNameSearch/Search/BusinessName",
    },
    "NM": {
        "code": "NM", "name": "New Mexico", "fips": "35", "counties": 33,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Direct State Tax Deed)",
        "redemption_period": "None post-sale (3-yr delinquency pre-sale)",
        "bidding_method": "Premium Bidding",
        "platforms": "NM Taxation & Revenue Dept (Property Tax Division) County Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Cheap desert/rural land in Valencia, Torrance, Deming/Luna, and Taos; verify road access, zoning, and utility distance.",
        "quiet_title": "State Tax Deed conveys title subject to 2-year challenge window → Quiet Title clears title insurance.",
        "sos_url": "https://portal.sos.state.nm.us/BFS/online/CorporationBusinessSearch",
    },
    "NY": {
        "code": "NY", "name": "New York", "fips": "36", "counties": 62,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "10%–12% (Lien counties) / N/A (Upstate In Rem Deed Counties)",
        "redemption_period": "None post-sale (Upstate In Rem) | 2 Yrs (Nassau/Suffolk/NYC Liens)",
        "bidding_method": "Premium Bidding (AuctionsInternational, NYSAuctions, Bid4Assets)",
        "platforms": "NYSAuctions.com, AuctionsInternational, County In Rem Sales",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Upstate counties run clean In Rem Tax Deed auctions (no post-sale redemption!), while Long Island/NYC use tax lien systems. Post-Tyler surplus rules active.",
        "quiet_title": "County Quitclaim Deed on In Rem sales; verify school & village tax survival (separate tax rolls!) and budget for Quiet Title.",
        "sos_url": "https://apps.dos.ny.gov/publicInquiry/",
    },
    "NC": {
        "code": "NC", "name": "North Carolina", "fips": "37", "counties": 100,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct Judicial Tax Deed)",
        "redemption_period": "10-Day Rolling Upset Bid Period (No Redemption After Confirmation!)",
        "bidding_method": "Premium Bidding + Rolling 10-Day Upset Bids (+5% or $750 min)",
        "platforms": "County Courthouse, Kania Law Firm (kanialawfirm.com), Zacchaeus Legal (ALL 100 Counties LIVE OneMap GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 100 Counties LIVE via NC OneMap GIS (owner, mailing, land/imp values, comps)! Each upset bid resets a new 10-day clock; once confirmed, deed is FINAL!",
        "quiet_title": "Judicial tax foreclosure deed under N.C.G.S. § 105-374 gives strong title; verify HOA/municipal assessment survival.",
        "sos_url": "https://www.sosnc.gov/online_services/search/by_title/_Business_Registration",
    },
    "ND": {
        "code": "ND", "name": "North Dakota", "fips": "38", "counties": 53,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Direct County Tax Deed)",
        "redemption_period": "None post-auction (3-yr delinquency pre-sale)",
        "bidding_method": "Premium Bidding (Annual November County Auditor Auctions)",
        "platforms": "County Auditor Public Auctions & Unsold OTC Inventory",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Unsold November parcels often available OTC at minimum bid; verify mineral rights severance (Bakken oil regions!).",
        "quiet_title": "County Deed; Quiet Title action needed for marketable title insurance.",
        "sos_url": "https://firststop.sos.nd.gov/search/business",
    },
    "OH": {
        "code": "OH", "name": "Ohio", "fips": "39", "counties": 88,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "18% Max (Tax Lien Counties) / N/A (Sheriff & Forfeited Deed Sales)",
        "redemption_period": "1 Year (Liens) | None Post-Confirmation (Sheriff/Forfeited Land Sales)",
        "bidding_method": "Bid-down (Liens) / Premium Bidding (RealAuction Sheriff & Auditor Forfeited Sales)",
        "platforms": "RealAuction (OH Sheriff Sales), County Auditor Forfeited Land Sales, County Land Banks",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Dual powerhouse: large metro counties sell tax lien portfolios to funds, while Auditor Forfeited Land Sales & Sheriff Foreclosures offer super-low-cost deeds!",
        "quiet_title": "Sheriff Foreclosure Deed gives strong judicial title; Auditor Forfeited Deed needs Quiet Title for title insurance.",
        "sos_url": "https://businesssearch.ohiosos.gov/",
    },
    "OK": {
        "code": "OK", "name": "Oklahoma", "fips": "40", "counties": 77,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "N/A (Direct County Resale Tax Deed — Legacy 8% Liens phased out)",
        "redemption_period": "None post-Resale (3-yr delinquency pre-June Resale)",
        "bidding_method": "Premium Bidding (2nd Monday in June Annual Resale + Commissioner's Sale OTC)",
        "platforms": "County Treasurer June Resale Auctions & County Commissioner's Sales",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "June Resale conveys direct Resale Tax Deed (no post-sale redemption!); unsold lots go to County Commissioner's Sale for pennies on the dollar.",
        "quiet_title": "Resale Tax Deed requires Quiet Title (~$2.5k–$3.5k) for title insurance; verify mineral rights (frequently severed in OK!).",
        "sos_url": "https://www.sos.ok.gov/corp/corpInquiryFind.aspx",
    },
    "OR": {
        "code": "OR", "name": "Oregon", "fips": "41", "counties": 36,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct County Foreclosed Deed)",
        "redemption_period": "None post-auction (2-yr pre-deed redemption)",
        "bidding_method": "Premium / Sealed Bidding",
        "platforms": "County Property Management / Sheriff Surplus Land Auctions (GovDeals, PublicSurplus)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Strict Oregon land-use/EFU (Exclusive Farm Use) zoning rules! Always verify buildability & Measure 49 / septic rules before bidding on rural land.",
        "quiet_title": "County Bargain & Sale / Quitclaim Deed — Quiet Title recommended for title insurance.",
        "sos_url": "https://egov.sos.state.or.us/br/pkg_web_name_srch_inq.login",
    },
    "PA": {
        "code": "PA", "name": "Pennsylvania", "fips": "42", "counties": 67,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "N/A (Upset / Judicial / Repository) | 10% (Philadelphia Sheriff Redeemable)",
        "redemption_period": "None (Upset/Judicial/Repository) | 9 Mos (Philadelphia Non-Vacant!)",
        "bidding_method": "3-Stage Funnel: Upset Sale → Judicial Sale → Repository OTC ($500–$1,500)",
        "platforms": "Bid4Assets, County Tax Claim Bureaus (67 Counties)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "CRITICAL PA RULE: Upset Sale does NOT wipe out mortgages/liens! Wait for JUDICIAL SALE (free & clear of mortgages) or REPOSITORY OTC (dirt-cheap, free & clear!).",
        "quiet_title": "Judicial & Repository sales extinguish most private liens (verify municipal water/sewer & IRS 120d); Quiet Title clears title insurance.",
        "sos_url": "https://file.dos.pa.gov/search/business",
    },
    "RI": {
        "code": "RI", "name": "Rhode Island", "fips": "44", "counties": 5,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "10% Flat (Months 1–6) + 1%/mo thereafter (16% Yr 1)",
        "redemption_period": "1 Year (Until Superior Court Foreclosure)",
        "bidding_method": "Bid-down % undivided interest (or Premium Bid)",
        "platforms": "Municipal Tax Collector Auctions (39 Cities & Towns)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "10% flat penalty right away even if redeemed quickly! Must file petition in RI Superior Court after 1 year to foreclose right of redemption.",
        "quiet_title": "Superior Court Foreclosure Decree clears fee-simple title (verify municipal utility liens).",
        "sos_url": "https://business.sos.ri.gov/CorpWeb/CorpSearch/CorpSearch.aspx",
    },
    "SC": {
        "code": "SC", "name": "South Carolina", "fips": "45", "counties": 46,
        "regime": "hybrid", "disclosure": True,
        "statutory_rate": "3% (Q1), 6% (Q2), 9% (Q3), 12% (Q4) — Capped at Opening Bid in Q4!",
        "redemption_period": "12 Months",
        "bidding_method": "Premium Bidding (Oct–Dec County Delinquent Tax Auctions)",
        "platforms": "County Delinquent Tax Collector Courthouse Auctions (46 Counties)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "WATCH THE SC Q4 CAP: In months 1–9, 3%/6%/9% applies to your FULL BID; in months 10–12, 12% applies ONLY up to the opening tax amount! Don't overbid!",
        "quiet_title": "Tax Deed after 12 months; 2-year statutory challenge window or Quiet Title (~$3k) for title insurance.",
        "sos_url": "https://businessfilings.sc.gov/BusinessFiling/Entity/Search",
    },
    "SD": {
        "code": "SD", "name": "South Dakota", "fips": "46", "counties": 66,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "10% Annual Interest",
        "redemption_period": "3 Years (City) / 4 Years (Rural)",
        "bidding_method": "Bid-down interest (10% down) / County Assignment",
        "platforms": "County Treasurer Annual December Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Steady 10% yield with low competition in rural counties; long 3–4 year wait to request Tax Deed.",
        "quiet_title": "Treasurer's Tax Deed after 60-day notice period → Quiet Title clears title insurance.",
        "sos_url": "https://sosenterprise.sd.gov/BusinessServices/Business/FilingSearch.aspx",
    },
    "TN": {
        "code": "TN", "name": "Tennessee", "fips": "47", "counties": 95,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "12% Annual Interest (1%/month)",
        "redemption_period": "1 Year (180 Days if 5–8 yrs delinquent; 90 Days if >8 yrs!)",
        "bidding_method": "Premium Bidding (Chancery / Circuit Court Tax Sales)",
        "platforms": "GovEase, CivicSource, County Clerk & Master / Chancery Court Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Judicial Chancery Court sales! Shorter 90-day / 180-day redemption on older delinquencies (T.C.A. § 67-5-2701). Do NOT rehab during redemption!",
        "quiet_title": "Chancery Court Clerk & Master's Deed carries strong judicial weight; verify title insurer after redemption expires.",
        "sos_url": "https://tnbear.tn.gov/Ecommerce/FilingSearch.aspx",
    },
    "TX": {
        "code": "TX", "name": "Texas", "fips": "48", "counties": 254,
        "regime": "redeemable_deed", "disclosure": False,
        "statutory_rate": "25% FLAT Penalty (Yr 1) | 50% FLAT Penalty (Yr 2 Homestead/Ag!)",
        "redemption_period": "6 Months (Non-Homestead/Land) | 2 Years (Homestead/Ag/Mineral)",
        "bidding_method": "Premium Bidding (1st Tuesday of Every Month!)",
        "platforms": "RealAuction, Linebarger Goggan (lgbs.com), Perdue Brandon (pbfcm.com), MVBA, County Constable",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "KING OF REDEEMABLE DEEDS (254 Counties): 25% flat penalty in 6 months (= 50%+ annualized!) or 50% in Yr 2! NON-DISCLOSURE STATE: county GIS hides deed prices — verify comps on MLS/Zillow! NEVER rehab during redemption!",
        "quiet_title": "Constable/Sheriff Tax Deed; wait out 6mo/2yr redemption + 1yr/2yr challenge window or file Quiet Title / Tax Title Services.",
        "sos_url": "https://mycpa.cpa.state.tx.us/coa/",
    },
    "UT": {
        "code": "UT", "name": "Utah", "fips": "49", "counties": 29,
        "regime": "tax_deed", "disclosure": False,
        "statutory_rate": "N/A (Direct County Tax Deed)",
        "redemption_period": "None post-sale (4-yr pre-sale delinquency)",
        "bidding_method": "Premium Bidding (May Annual Auctions)",
        "platforms": "PublicSurplus, Bid4Assets, County Auditor May Auctions",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Instant tax deed at May auctions; watch for landlocked desert parcels, water rights, and unplatted remote acreage.",
        "quiet_title": "Auditor's Tax Deed — Quiet Title action needed for title insurance.",
        "sos_url": "https://secure.utah.gov/bes/",
    },
    "VT": {
        "code": "VT", "name": "Vermont", "fips": "50", "counties": 14,
        "regime": "redeemable_deed", "disclosure": True,
        "statutory_rate": "12% Annual (1%/month)",
        "redemption_period": "1 Year",
        "bidding_method": "Premium Bidding",
        "platforms": "Town Tax Collector Auctions (247 Towns & Cities)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Town-level auctions with 1%/month redemption interest; check Act 250 / wastewater permit requirements on rural VT land.",
        "quiet_title": "Tax Collector's Deed after 1 year; Quiet Title recommended for title insurance.",
        "sos_url": "https://bizfilings.vermont.gov/online/BusinessInquire",
    },
    "VA": {
        "code": "VA", "name": "Virginia", "fips": "51", "counties": 133,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct Judicial Special Commissioner Deed)",
        "redemption_period": "None post-court confirmation (Judicial Tax Sale)",
        "bidding_method": "Premium Bidding",
        "platforms": "Taxing Authority Consulting Services (TACS / taxva.com), Bid4Assets, Sands Anderson (ALL 133 Localities LIVE VGIN GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 133 Counties & Independent Cities LIVE via VA VGIN GIS! Judicial tax sales run by Special Commissioners (TACS) wipe out mortgages cleanly upon court confirmation!",
        "quiet_title": "Circuit Court Special Commissioner's Deed delivers high-quality judicial title; many VA title companies insure directly!",
        "sos_url": "https://cis.scc.virginia.gov/EntitySearch/Index",
    },
    "WA": {
        "code": "WA", "name": "Washington", "fips": "53", "counties": 39,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct Judicial Treasurer Tax Deed)",
        "redemption_period": "None (3-year pre-sale delinquency)",
        "bidding_method": "Premium Bidding",
        "platforms": "Bid4Assets, RealAuction, County Treasurer Foreclosure Sales",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Clean judicial foreclosure auctions online via Bid4Assets (King, Pierce, Spokane, Kitsap, Okanogan). Watch for wetlands, critical areas, and water availability (Hirst rule)!",
        "quiet_title": "Treasurer's Tax Deed after judicial foreclosure; 3-year challenge period or Quiet Title / Tax Title Services.",
        "sos_url": "https://ccfs.sos.wa.gov/#/",
    },
    "WV": {
        "code": "WV", "name": "West Virginia", "fips": "54", "counties": 55,
        "regime": "tax_lien", "disclosure": True,
        "statutory_rate": "12% Annual Interest (1%/month)",
        "redemption_period": "18 Months (Post-2022 State Auditor Centralized Rules)",
        "bidding_method": "Premium Bidding (State Auditor Online / Regional Auctions)",
        "platforms": "WV State Auditor (wvsao.gov) & Online Delinquent Land Sales (ALL 55 Counties LIVE WV GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 55 Counties LIVE via WV GIS Technical Center (owner, mailing, legal, acres)! 2022 reform centralized sales under WV State Auditor; watch for severed coal/gas rights & steep terrain!",
        "quiet_title": "State Auditor Tax Deed after notice-to-redeem window; Quiet Title recommended for retail resale.",
        "sos_url": "https://apps.sos.wv.gov/business/corporations/",
    },
    "WI": {
        "code": "WI", "name": "Wisconsin", "fips": "55", "counties": 72,
        "regime": "tax_deed", "disclosure": True,
        "statutory_rate": "N/A (Direct County Foreclosed Tax Deed)",
        "redemption_period": "None post-auction (County takes deed after 2–3 yrs, then auctions)",
        "bidding_method": "Premium / Sealed Bidding (WisconsinSurplus.com)",
        "platforms": "WisconsinSurplus.com, County Treasurer/Clerk Auctions (ALL 72 Counties LIVE Statewide GIS!)",
        "gis_tier": "live_statewide_gis",
        "key_notes": "ALL 72 Counties LIVE via Wisconsin Statewide Parcels DB (owner, mailing, ESTFMKVALUE, land/imp values, comps)! Watch for post-Tyler surplus equity rules & lake/wetland setbacks.",
        "quiet_title": "County Quitclaim Deed — Quiet Title action needed for marketable title insurance.",
        "sos_url": "https://apps.dfi.wi.gov/apps/corpsearch/search.aspx",
    },
    "WY": {
        "code": "WY", "name": "Wyoming", "fips": "56", "counties": 23,
        "regime": "tax_lien", "disclosure": False,
        "statutory_rate": "15% Annual Interest + 3% Statutory Penalty",
        "redemption_period": "4 Years (Longest Redemption Window in U.S.)",
        "bidding_method": "Random / Rotational Lottery (County Treasurer Annual Sales)",
        "platforms": "County Treasurer Summer Auctions (23 Counties)",
        "gis_tier": "nationwide_geocoder",
        "key_notes": "Non-disclosure state. Strong 15% interest + 3% penalty on day 1, with low institutional bidding pressure because of random selection, but 4-year wait to deed.",
        "quiet_title": "County Treasurer's Tax Deed after 4 years + statutory notices → Quiet Title.",
        "sos_url": "https://wyobiz.wyo.gov/Business/FilingSearch.aspx",
    },
}

STATE_NAME_TO_CODE: Dict[str, str] = {}
STATE_FIPS_TO_CODE: Dict[str, str] = {}
for _sc, _sm in US_STATES_50.items():
    STATE_NAME_TO_CODE[_sc.lower()] = _sc
    STATE_NAME_TO_CODE[_sm["name"].lower()] = _sc
    STATE_NAME_TO_CODE[_sm["name"].lower().replace(" ", "")] = _sc
    STATE_FIPS_TO_CODE[_sm["fips"]] = _sc

# Live verified free statewide GIS endpoints (tested HTTP 200 & field-verified)
STATEWIDE_GIS_ENDPOINTS = {
    "NC": {
        "url": "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/0/query",
        "name": "North Carolina OneMap Statewide Parcels (100 Counties)",
        "timeout": 12,
    },
    "WI": {
        "url": "https://services3.arcgis.com/n6uYoouQZW75n5WI/arcgis/rest/services/Wisconsin_Statewide_Parcels_DB/FeatureServer/0/query",
        "name": "Wisconsin Statewide Parcels DB (72 Counties)",
        "timeout": 12,
    },
    "NJ": {
        "url": "https://maps.nj.gov/arcgis/rest/services/Framework/Cadastral/MapServer/0/query",
        "name": "New Jersey NJGIN Statewide Cadastral (21 Counties w/ Recorded Sales)",
        "timeout": 14,
    },
    "MN": {
        "url": "https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/plan_prism_minnesota/FeatureServer/0/query",
        "name": "Minnesota MnGeo PRISM Statewide Parcels (87 Counties)",
        "timeout": 15,
    },
    "IN": {
        "url": "https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0/query",
        "name": "IndianaMap Statewide Parcels (92 Counties)",
        "timeout": 12,
    },
    "WV": {
        "url": "https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/0/query",
        "name": "West Virginia GIS Statewide Parcels (55 Counties)",
        "timeout": 12,
    },
    "VA": {
        "url": "https://vginmaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/MapServer/0/query",
        "name": "Virginia VGIN Statewide Parcels (133 Counties & Cities)",
        "timeout": 12,
    },
    "CT": {
        "url": "https://services3.arcgis.com/3FL1kr7L4LvwA2Kb/arcgis/rest/services/Connecticut_CAMA_and_Parcel_Layer/FeatureServer/0/query",
        "name": "Connecticut 2026 Statewide CAMA & Parcels (169 Towns w/ Recorded Sales)",
        "timeout": 14,
    },
}

# All 169 Connecticut Town_Name values (exact live CT GIS spelling incl. Deep_river & Greenwhich!)
CT_TOWNS_169 = [
    "Andover", "Ansonia", "Ashford", "Avon", "Barkhamsted", "Beacon Falls", "Berlin", "Bethany",
    "Bethel", "Bethlehem", "Bloomfield", "Bolton", "Bozrah", "Branford", "Bridgeport", "Bridgewater",
    "Bristol", "Brookfield", "Brooklyn", "Burlington", "Canaan", "Canterbury", "Canton", "Chaplin",
    "Cheshire", "Chester", "Clinton", "Colchester", "Colebrook", "Columbia", "Cornwall", "Coventry",
    "Cromwell", "Danbury", "Darien", "Deep_river", "Derby", "Durham", "East Granby", "East Haddam",
    "East Hampton", "East Hartford", "East Haven", "East Lyme", "East Windsor", "Eastford", "Easton",
    "Ellington", "Enfield", "Essex", "Fairfield", "Farmington", "Franklin", "Glastonbury", "Goshen",
    "Granby", "Greenwhich", "Griswold", "Groton", "Guilford", "Haddam", "Hamden", "Hampton", "Hartford",
    "Hartland", "Harwinton", "Hebron", "Kent", "Killingly", "Killingworth", "Lebanon", "Ledyard",
    "Lisbon", "Litchfield", "Lyme", "Madison", "Manchester", "Mansfield", "Marlborough", "Meriden",
    "Middlebury", "Middlefield", "Middletown", "Milford", "Monroe", "Montville", "Morris", "Naugatuck",
    "New Britain", "New Canaan", "New Fairfield", "New Hartford", "New Haven", "New London",
    "New Milford", "Newington", "Newtown", "Norfolk", "North Branford", "North Canaan", "North Haven",
    "North Stonington", "Norwalk", "Norwich", "Old Lyme", "Old Saybrook", "Orange", "Oxford",
    "Plainfield", "Plainville", "Plymouth", "Pomfret", "Portland", "Preston", "Prospect", "Putnam",
    "Redding", "Ridgefield", "Rocky Hill", "Roxbury", "Salem", "Salisbury", "Scotland", "Seymour",
    "Sharon", "Shelton", "Sherman", "Simsbury", "Somers", "South Windsor", "Southbury", "Southington",
    "Sprague", "Stafford", "Stamford", "Sterling", "Stonington", "Stratford", "Suffield", "Thomaston",
    "Thompson", "Tolland", "Torrington", "Trumbull", "Union", "Vernon", "Voluntown", "Wallingford",
    "Warren", "Washington", "Waterbury", "Waterford", "Watertown", "West Hartford", "West Haven",
    "Westbrook", "Weston", "Westport", "Wethersfield", "Willington", "Wilton", "Winchester", "Windham",
    "Windsor", "Windsor Locks", "Wolcott", "Woodbridge", "Woodbury", "Woodstock",
]

CT_COUNTY_FIPS_MAP = {
    "09001": "Fairfield",
    "09003": "Hartford",
    "09005": "Litchfield",
    "09007": "Middlesex",
    "09009": "New Haven",
    "09011": "New London",
    "09013": "Tolland",
    "09015": "Windham",
}

# Build SmartMLS 4-letter + full-name alias table -> exact CT GIS Town_Name
CT_TOWN_ALIASES: Dict[str, str] = {}
for _tn in CT_TOWNS_169:
    _disp = _tn.replace("_", " ")
    CT_TOWN_ALIASES[_disp.upper()] = _tn
    CT_TOWN_ALIASES[_disp.replace(" ", "").upper()] = _tn
    if " " not in _disp and len(_disp) >= 4:
        CT_TOWN_ALIASES.setdefault(_disp[:4].upper(), _tn)

# Explicit SmartMLS / CAMA 4-letter codes (multi-word & disambiguated towns)
CT_TOWN_ALIASES.update({
    "DEEP RIVER": "Deep_river", "DRIV": "Deep_river", "DEEP": "Deep_river",
    "GREENWICH": "Greenwhich", "GREE": "Greenwhich", "GRNW": "Greenwhich", "GREN": "Greenwhich",
    "BFAL": "Beacon Falls", "BEAC": "Beacon Falls",
    "EGRA": "East Granby", "EHAD": "East Haddam", "EHAM": "East Hampton",
    "EHAR": "East Hartford", "EHAF": "East Hartford", "EHTF": "East Hartford",
    "EHAV": "East Haven", "ELYM": "East Lyme", "EWIN": "East Windsor",
    "ESFD": "Eastford", "ESTN": "Easton",
    "NBRI": "New Britain", "NEWB": "New Britain",
    "NCAN": "New Canaan", "NFAI": "New Fairfield", "NHAR": "New Hartford",
    "NHAV": "New Haven", "NHVN": "New Haven",
    "NLON": "New London", "NMIL": "New Milford", "NEWT": "Newtown", "NWGT": "Newington",
    "NBRA": "North Branford", "NCNA": "North Canaan", "NOCA": "North Canaan",
    "NOHA": "North Haven", "NHVN2": "North Haven", "NSTO": "North Stonington",
    "OLYM": "Old Lyme", "OSAY": "Old Saybrook",
    "RHIL": "Rocky Hill", "ROCK": "Rocky Hill",
    "SWIN": "South Windsor", "SBUR": "Southbury", "STHN": "Southington", "SOUT": "Southington",
    "WHAR": "West Hartford", "WHAF": "West Hartford", "WHTF": "West Hartford",
    "WHAV": "West Haven", "WHVN": "West Haven",
    "WBRK": "Westbrook", "WSTN": "Weston", "WSTP": "Westport", "WETH": "Wethersfield",
    "WLOC": "Windsor Locks", "WINL": "Windsor Locks", "WLKS": "Windsor Locks",
    "WIND": "Windsor", "WNDH": "Windham", "WINC": "Winchester", "WINSTED": "Winchester",
    "BRIG": "Bridgeport", "BDPT": "Bridgeport", "BRID": "Bridgeport", "BRGW": "Bridgewater",
    "BRIS": "Bristol", "BRKF": "Brookfield", "BKLY": "Brooklyn",
    "NRWK": "Norwalk", "NORW": "Norwalk", "NRWC": "Norwich",
    "WTBY": "Waterbury", "WATE": "Waterbury", "WTFD": "Waterford", "WTTN": "Watertown",
    "MIDD": "Middletown", "MDBY": "Middlebury", "MDFL": "Middlefield",
    "MDBR": "Middlebury", "PLFD": "Plainfield", "PLNV": "Plainville",
    "STFD": "Stamford", "STAM": "Stamford", "STRT": "Stratford", "STRA": "Stratford",
    "STON": "Stonington", "STAF": "Stafford", "SUFF": "Suffield",
    "THOM": "Thomaston", "THMP": "Thompson", "TORR": "Torrington",
    "WDBR": "Woodbridge", "WDBY": "Woodbury", "WDST": "Woodstock",
    "KILL": "Killingly", "KLWT": "Killingworth",
    "HART": "Hartford", "HTFD": "Hartford", "HRLD": "Hartland", "HARW": "Harwinton",
    "MANC": "Manchester", "MCHS": "Manchester", "MANS": "Mansfield", "MARL": "Marlborough",
    "GRNB": "Granby", "GRAN": "Granby", "BLMF": "Bloomfield",
    "WALL": "Wallingford", "WLFD": "Wallingford", "NAUG": "Naugatuck",
    "GLAS": "Glastonbury", "ENFI": "Enfield", "SIMS": "Simsbury", "FARM": "Farmington",
    "MERI": "Meriden", "MILF": "Milford", "DANB": "Danbury", "FAIR": "Fairfield",
    "GROT": "Groton", "GUIL": "Guilford", "HAMD": "Hamden", "CHES": "Cheshire",
    "SHEL": "Shelton", "TRUM": "Trumbull", "VERN": "Vernon", "BLOOM": "Bloomfield",
})


def parse_ct_mbl_query(raw_query: str) -> Optional[Dict[str, str]]:
    """
    Parse Connecticut SmartMLS / CAMA Map-Block-Lot formats into {town_sql, map, block, lot, unit}:
      - 'EWIN M:112 B:16 L:11'
      - 'NBRI M:C6D B:198'  (2-part Map + Block towns like New Britain!)
      - 'SUFF M:0001H B:00001 L:00010'
      - 'East Windsor M:112 B:16 L:11'
      - 'CT EWIN M:112 B:16 L:11'
      - 'M:112 B:16 L:11 East Windsor'
      - 'CT East Windsor 112-16-11' / 'East Windsor 112 16 011' (when CT/town present)
      - 'EWIN 112-16-11'
    """
    q = str(raw_query or "").strip()
    if not q:
        return None
    q_up = re.sub(r"\s+", " ", q.upper()).strip()
    has_ct_prefix = bool(re.search(r"(?:^|\b)(?:CT|CONNECTICUT)(?:\b|$)", q_up))
    q_work = re.sub(r"^(?:CT|CONNECTICUT)[\s,:-]+|[\s,]+(?:CT|CONNECTICUT)$", "", q_up).strip()

    def _resolve_ct_town_from_rem(rem: str) -> str:
        rem_clean = re.sub(r"[^A-Z\s]", "", rem).strip()
        if not rem_clean:
            return ""
        if rem_clean in CT_TOWN_ALIASES:
            return CT_TOWN_ALIASES[rem_clean]
        for alias in sorted(CT_TOWN_ALIASES.keys(), key=len, reverse=True):
            if len(alias) >= 4 and re.search(rf"\b{re.escape(alias)}\b", rem_clean):
                return CT_TOWN_ALIASES[alias]
        return ""

    # Pattern 1A: Explicit M:<map> [B:<block>] L:<lot> [U:<unit>] (SmartMLS / CT Vision CAMA)
    m_mbl = re.search(
        r"\bM(?:AP)?\s*[:#-]?\s*([A-Z0-9\.-]+)"
        r"(?:\s+B(?:L(?:OC)?K)?\s*[:#-]?\s*([A-Z0-9\.-]+))?"
        r"\s+L(?:OT)?\s*[:#-]?\s*([A-Z0-9\.-]+)"
        r"(?:\s+U(?:NIT)?\s*[:#-]?\s*([A-Z0-9\.-]+))?",
        q_work,
    )
    if m_mbl:
        rem = (q_work[:m_mbl.start()] + " " + q_work[m_mbl.end():]).strip(" ,;-/")
        town_sql = _resolve_ct_town_from_rem(rem)
        # Require either valid CT town alias OR explicit CT marker (avoid hijacking MD "MAP 12 PARCEL 4"!)
        if town_sql or has_ct_prefix:
            return {
                "town_sql": town_sql,
                "map": m_mbl.group(1).strip(),
                "block": (m_mbl.group(2) or "").strip(),
                "lot": m_mbl.group(3).strip(),
                "unit": (m_mbl.group(4) or "").strip(),
            }

    # Pattern 1B: 2-part SmartMLS / CT CAMA M:<map> B:<block> (no L:<lot>, e.g. "NBRI M:C6D B:198")
    m_mb = re.search(
        r"\bM(?:AP)?\s*[:#-]?\s*([A-Z0-9\.]+)"
        r"\s+B(?:L(?:OC)?K)?\s*[:#-]?\s*([A-Z0-9\.-]+)"
        r"(?:\s+U(?:NIT)?\s*[:#-]?\s*([A-Z0-9\.-]+))?",
        q_work,
    )
    if m_mb:
        rem = (q_work[:m_mb.start()] + " " + q_work[m_mb.end():]).strip(" ,;-/")
        town_sql = _resolve_ct_town_from_rem(rem)
        if town_sql or has_ct_prefix:
            return {
                "town_sql": town_sql,
                "map": m_mb.group(1).strip(),
                "block": m_mb.group(2).strip(),
                "lot": "",
                "unit": (m_mb.group(3) or "").strip(),
            }

    # Pattern 2: "<CT Town / SmartMLS 4-letter code> <map>[-/ ]<block>[-/ ]<lot>"
    for alias in sorted(CT_TOWN_ALIASES.keys(), key=len, reverse=True):
        if len(alias) < 4:
            continue
        m_t = re.match(rf"^{re.escape(alias)}[\s,:-]+(\d{{1,4}})[\s\-/](\d{{1,4}}[A-Z]?)[\s\-/](\d{{1,4}}[A-Z]?)$", q_work)
        if m_t:
            ambig = {"KENT", "LIME", "LYME", "AVON", "BATH", "EAST", "WEST", "ROCK", "DEEP", "WARR", "WASH", "PORT", "UNIO", "SALE", "ORAN", "MIDD", "MADI", "MONR", "MORR", "BERL", "BRIS", "CLIN", "COLU", "DERB", "DURH", "ESSE", "FAIR", "FRAN", "HAMP", "HART", "HEBR", "LEBA", "LISB", "MANS", "MILF", "NORF", "OXFO", "PLYM", "PUTN", "SHAR", "STER", "STRA", "VERN", "WOOD"}
            if has_ct_prefix or (alias not in ambig and (" " in alias or alias in ("EWIN", "SWIN", "NHAV", "NBRI", "EHAR", "EHAF", "WHAR", "WHAF", "NLON", "NMIL", "NCAN", "NFAI", "NHAR", "NBRA", "NSTO", "EHAV", "EGRA", "EHAD", "EHAM", "ELYM", "WHAV", "WLOC", "WINL", "OLYM", "OSAY", "BFAL", "DRIV", "RHIL", "WTBY", "NRWK", "NRWC", "STAM", "WETH", "GLAS", "SUFF"))):
                return {
                    "town_sql": CT_TOWN_ALIASES[alias],
                    "map": m_t.group(1),
                    "block": m_t.group(2),
                    "lot": m_t.group(3),
                    "unit": "",
                }
    return None


def is_ct_mbl_pattern(raw_query: str) -> bool:
    return parse_ct_mbl_query(raw_query) is not None


FIPS_TO_STATE: Dict[str, str] = {
    str(meta.get("fips") or "").zfill(2): code
    for code, meta in US_STATES_50.items()
    if meta.get("fips")
}


def parse_landportal_url(raw_query: str) -> Optional[Dict[str, Any]]:
    """
    Decode any Land Portal property URL into structured parcel identifiers without requiring login:
      e.g. 'https://landportal.com/?property=Zmlwcz0wOTAwMyZsbF91dWlkPTI1NDQwNDQ1JmFwbj1TVUZGIE06MDAwMUggQjowMDAwMSBMOjAwMDEw'
      -> {'url': ..., 'fips': '09003', 'state': 'CT', 'county_fips': '003', 'll_uuid': '25440445',
          'apn': 'SUFF M:0001H B:00001 L:00010', 'ct_mbl': {...}, 'extra_text': '...'}
    """
    q = str(raw_query or "").strip()
    if not q or "landportal.com" not in q.lower():
        return None
    m_url = re.search(r"https?://(?:www\.)?landportal\.com[^\s<>\"']+", q, re.I)
    if not m_url:
        return None
    url_str = m_url.group(0).rstrip(".,);]")
    extra_text = (q[:m_url.start()] + " " + q[m_url.end():]).strip()
    try:
        parsed = urllib.parse.urlparse(url_str)
        qs = urllib.parse.parse_qs(parsed.query)
        prop_tok = (qs.get("property") or [""])[0].strip()
        if not prop_tok:
            return None
        # Decode Base64 (handle both standard & URL-safe + missing padding)
        tok_padded = prop_tok + ("=" * (-len(prop_tok) % 4))
        try:
            decoded_bytes = base64.b64decode(tok_padded)
        except Exception:
            decoded_bytes = base64.urlsafe_b64decode(tok_padded)
        decoded_str = decoded_bytes.decode("utf-8", errors="ignore").strip()
        inner = urllib.parse.parse_qs(decoded_str)
        fips = (inner.get("fips") or [""])[0].strip()
        ll_uuid = (inner.get("ll_uuid") or inner.get("propertyid") or [""])[0].strip()
        apn = (inner.get("apn") or [""])[0].strip()
        state_code = FIPS_TO_STATE.get(fips[:2].zfill(2), "") if len(fips) >= 2 else ""
        county_fips = fips[2:5] if len(fips) >= 5 else ""
        ct_mbl = parse_ct_mbl_query(apn) if state_code == "CT" else None
        if not ct_mbl and state_code == "CT" and apn:
            ct_mbl = parse_ct_mbl_query(f"CT {apn}")
        resolved_query = apn if state_code == "CT" else (f"{state_code} {apn}".strip() if (state_code and apn) else apn)
        return {
            "url": url_str,
            "decoded_raw": decoded_str,
            "fips": fips,
            "state": state_code,
            "county_fips": county_fips,
            "ll_uuid": ll_uuid,
            "apn": apn,
            "ct_mbl": ct_mbl,
            "resolved_query": resolved_query,
            "extra_text": extra_text,
        }
    except Exception:
        return None

FEMA_NFHL_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
USFWS_NWI_URL = "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0/query"
CENSUS_GEOCODER_URL = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"


# ==============================================================================
# 2. UTILITY HELPERS (STATE DETECTION, GEOMETRY, FEMA/NWI, GEOCODING)
# ==============================================================================

def normalize_state_code(raw: str) -> Optional[str]:
    if not raw:
        return None
    cleaned = re.sub(r"[^a-zA-Z\s]", "", str(raw)).strip().lower()
    if not cleaned:
        return None
    if cleaned in STATE_NAME_TO_CODE:
        return STATE_NAME_TO_CODE[cleaned]
    compact = cleaned.replace(" ", "")
    if compact in STATE_NAME_TO_CODE:
        return STATE_NAME_TO_CODE[compact]
    return None


def detect_us_state_from_query(raw_query: str) -> Optional[str]:
    """
    Detect an explicit U.S. state abbreviation or full state name in a query
    without causing false positives on common English words ('in', 'or', 'me', 'hi', 'ok', 'de', 'la', 'ma', 'pa', 'va').
    """
    q = str(raw_query or "").strip()
    if not q:
        return None

    # 0A. Land Portal property URLs (Base64 FIPS -> state code!)
    lp = parse_landportal_url(q)
    if lp and lp.get("state"):
        return lp["state"]

    # 0B. Connecticut SmartMLS / CAMA Map-Block-Lot IDs (e.g. "EWIN M:112 B:16 L:11", "NBRI M:C6D B:198")
    if is_ct_mbl_pattern(q):
        return "CT"

    # 1. Explicit full state names (longest first, e.g. 'North Carolina', 'West Virginia', 'New Jersey')
    full_names = sorted(
        [(m["name"], code) for code, m in US_STATES_50.items()],
        key=lambda x: len(x[0]),
        reverse=True,
    )
    for name, code in full_names:
        if re.search(rf"\b{re.escape(name)}\b", q, re.I):
            # Avoid false match on "Washington St" or "Virginia Ave" or "Georgia Rd" unless trailing or comma-preceded
            if name in ("Washington", "Virginia", "Georgia", "Delaware", "Maryland", "Indiana", "Colorado", "Illinois", "Arkansas", "Nevada", "Maine", "Oregon", "Montana", "Wyoming"):
                if re.search(rf"\b{re.escape(name)}\s+(st|street|ave|avenue|rd|road|dr|drive|ln|lane|blvd|ct|way|pl|pkwy|cir|hwy)\b", q, re.I):
                    continue
            return code

    # 2. Trailing/comma-delimited 2-letter state code (e.g., "1600 Congress Ave, Austin, TX 78701" or "Raleigh, NC" or "TX 12345")
    m_end = re.search(r"(?:,|\s)\s*([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?\s*$", q)
    if m_end:
        st = m_end.group(1).upper()
        if st in US_STATES_50:
            return st

    # Case-insensitive comma + 2-letter state + optional ZIP (e.g. "austin, tx 78701" or "charlotte, nc")
    m_ci = re.search(r",\s*([a-zA-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?\s*$", q)
    if m_ci:
        st = m_ci.group(1).upper()
        if st in US_STATES_50:
            return st

    # Case-insensitive 2-letter state right before a 5-digit ZIP at end (e.g. "100 main st austin tx 78701")
    m_zip = re.search(r"\b([a-zA-Z]{2})\s+\d{5}(?:-\d{4})?\s*$", q)
    if m_zip:
        st = m_zip.group(1).upper()
        if st in US_STATES_50:
            return st

    # Leading unambiguous uppercase 2-letter state prefix (e.g. "NC 1703498211" or "WI 123-456" or "TX 400 Main St")
    # Exclude English prepositions/words when lowercase: in, or, me, hi, ok, de, la, ma, pa, al, oh
    ambiguous_2 = {"IN", "OR", "ME", "HI", "OK", "DE", "LA", "MA", "PA", "AL", "OH", "ID", "CO", "MD", "IL", "AR"}
    m_lead = re.match(r"^([A-Za-z]{2})\s+(.+)$", q)
    if m_lead:
        raw_st = m_lead.group(1)
        st = raw_st.upper()
        if st in US_STATES_50:
            if st not in ambiguous_2 or raw_st.isupper():
                # Avoid matching "ST 123" etc. (already guaranteed in US_STATES_50)
                return st

    return None


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(str(v).replace("$", "").replace(",", "").strip())
    except Exception:
        return default


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if not (lat1 and lon1 and lat2 and lon2):
        return 0.0
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(min(1.0, math.sqrt(a))), 2)


def _polygon_centroid_and_dims(geom: Optional[Dict[str, Any]]) -> Tuple[float, float, float, str, float]:
    """Compute (lat, lon, acres_est, dims_str, min_side_ft) from WGS84 ArcGIS polygon rings."""
    if not geom:
        return 0.0, 0.0, 0.0, "See Plat", 999.0
    rings = geom.get("rings")
    if not rings or not rings[0]:
        if geom.get("x") and geom.get("y"):
            return float(geom["y"]), float(geom["x"]), 0.0, "See Plat", 999.0
        return 0.0, 0.0, 0.0, "See Plat", 999.0
    pts = rings[0]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    # Approximate feet dimensions at latitude cy
    ft_per_deg_lat = 364000.0
    ft_per_deg_lon = 364000.0 * math.cos(math.radians(cy))
    w_ft = abs(max(xs) - min(xs)) * ft_per_deg_lon
    h_ft = abs(max(ys) - min(ys)) * ft_per_deg_lat
    # Shoelace area in sq ft
    area_sq_deg = 0.0
    for i in range(len(pts) - 1):
        area_sq_deg += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    area_sqft = abs(area_sq_deg) * 0.5 * ft_per_deg_lat * ft_per_deg_lon
    acres_est = round(area_sqft / 43560.0, 3) if area_sqft > 50 else 0.0
    min_side = round(min(w_ft, h_ft), 1) if (w_ft > 1 and h_ft > 1) else 999.0
    dims_str = f"~{w_ft:.0f} ft x {h_ft:.0f} ft" if (w_ft > 5 and h_ft > 5) else "See Plat"
    return round(cy, 6), round(cx, 6), acres_est, dims_str, min_side


def fetch_fema_flood_live(lat: float, lon: float) -> str:
    if not (lat and lon):
        return "Verify FEMA"
    try:
        r = requests.get(
            FEMA_NFHL_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "FLD_ZONE,ZONE_SUBTY",
                "returnGeometry": "false",
                "f": "json",
            },
            timeout=8,
        )
        feats = r.json().get("features", [])
        if feats:
            a = feats[0]["attributes"]
            z = str(a.get("FLD_ZONE") or "X").strip()
            sub = str(a.get("ZONE_SUBTY") or "").strip()
            return f"Zone {z} ({sub[:38]})" if sub and sub != "None" else f"Zone {z}"
        return "Zone X (Minimal)"
    except Exception:
        return "Verify FEMA"


def fetch_nwi_wetland_live(lat: float, lon: float) -> str:
    if not (lat and lon):
        return "Verify NWI"
    try:
        r = requests.get(
            USFWS_NWI_URL,
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "WETLAND_TYPE",
                "returnGeometry": "false",
                "f": "json",
            },
            timeout=8,
        )
        feats = r.json().get("features", [])
        if feats:
            types = sorted(set(str(x["attributes"].get("WETLAND_TYPE") or "").strip() for x in feats if x["attributes"].get("WETLAND_TYPE")))
            if types:
                return ", ".join(types)
        return "None"
    except Exception:
        return "None (Verify)"


def geocode_us_address_live(address_query: str) -> Optional[Dict[str, Any]]:
    """
    Universal 3,143-County Free Geocoder:
      1. Official U.S. Census Geocoder (returns exact lat, lon, County, State, State/County FIPS, ZIP)
      2. OpenStreetMap Nominatim fallback (for rural roads, subdivisions, or city+state queries)
    """
    q = str(address_query or "").strip()
    if not q or len(q) < 4:
        return None

    # 1. U.S. Census Geocoder
    try:
        r = requests.get(
            CENSUS_GEOCODER_URL,
            params={
                "address": q,
                "benchmark": "Public_AR_Current",
                "vintage": "Current_Current",
                "format": "json",
            },
            timeout=9,
        )
        if r.status_code == 200:
            matches = (r.json().get("result") or {}).get("addressMatches") or []
            if matches:
                m = matches[0]
                coords = m.get("coordinates") or {}
                comp = m.get("addressComponents") or {}
                geos = m.get("geographies") or {}
                counties = geos.get("Counties") or []
                states = geos.get("States") or []

                county_name = ""
                county_fips = ""
                state_fips = ""
                if counties:
                    county_name = str(counties[0].get("BASENAME") or counties[0].get("NAME") or "").strip()
                    county_name = re.sub(r"\s+(County|Parish|Borough|Census Area)$", "", county_name, flags=re.I)
                    county_fips = str(counties[0].get("COUNTY") or "").strip()
                    state_fips = str(counties[0].get("STATE") or "").strip()
                st_code = str(comp.get("state") or "").upper()
                if not st_code and states:
                    st_code = str(states[0].get("STUSAB") or "").upper()
                if not st_code and state_fips in STATE_FIPS_TO_CODE:
                    st_code = STATE_FIPS_TO_CODE[state_fips]

                matched_addr = str(m.get("matchedAddress") or q).strip()
                street_exact = matched_addr.split(",")[0].strip() if "," in matched_addr else " ".join(p for p in [comp.get("fromAddress"), comp.get("preDirection"), comp.get("streetName"), comp.get("suffixType"), comp.get("suffixDirection")] if p).strip()
                return {
                    "matched_address": matched_addr,
                    "street": street_exact,
                    "city": str(comp.get("city") or "").title(),
                    "state": st_code,
                    "zip": str(comp.get("zip") or "").strip(),
                    "county": county_name or "County",
                    "state_fips": state_fips,
                    "county_fips": county_fips,
                    "fips5": f"{state_fips}{county_fips}" if (state_fips and county_fips) else "",
                    "lat": round(float(coords.get("y") or 0.0), 6),
                    "lon": round(float(coords.get("x") or 0.0), 6),
                    "source": "U.S. Census Geocoder (3,143 Counties)",
                }
    except Exception:
        pass

    # 2. Nominatim fallback (only if query looks like a US address/place, never pure APN)
    if re.search(r"[a-zA-Z]{3,}", q):
        try:
            r = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q, "countrycodes": "us", "format": "json", "addressdetails": 1, "limit": 1},
                headers={"User-Agent": "LandsswapRealEstateBot/2.0 (tax-sale-research)"},
                timeout=8,
            )
            if r.status_code == 200:
                items = r.json() or []
                if items:
                    it = items[0]
                    ad = it.get("address") or {}
                    st_raw = ad.get("state") or ""
                    st_code = normalize_state_code(st_raw) or detect_us_state_from_query(q) or ""
                    if st_code:
                        county_raw = str(ad.get("county") or "").strip()
                        county_clean = re.sub(r"\s+(County|Parish|Borough|City and Borough)$", "", county_raw, flags=re.I)
                        street = " ".join(p for p in [ad.get("house_number"), ad.get("road")] if p).strip()
                        city = str(ad.get("city") or ad.get("town") or ad.get("village") or ad.get("hamlet") or "").strip()
                        return {
                            "matched_address": str(it.get("display_name") or q).split(", United States")[0].strip(),
                            "street": street or q.split(",")[0].strip(),
                            "city": city,
                            "state": st_code,
                            "zip": str(ad.get("postcode") or "").split("-")[0].strip(),
                            "county": county_clean or city or "County",
                            "state_fips": US_STATES_50[st_code]["fips"],
                            "county_fips": "",
                            "fips5": "",
                            "lat": round(float(it.get("lat") or 0.0), 6),
                            "lon": round(float(it.get("lon") or 0.0), 6),
                            "source": "OpenStreetMap Nominatim Geocoder",
                        }
        except Exception:
            pass

    return None


def fetch_census_acs_county_optional(state_fips: str, county_fips: str) -> Optional[Dict[str, Any]]:
    """Optional U.S. Census ACS 5-year county median home value & income when CENSUS_API_KEY env var is configured."""
    key = os.environ.get("CENSUS_API_KEY", "").strip()
    if not key or not state_fips or not county_fips:
        return None
    try:
        r = requests.get(
            "https://api.census.gov/data/2023/acs/acs5",
            params={
                "get": "NAME,B25077_001E,B19013_001E,B01003_001E",
                "for": f"county:{county_fips}",
                "in": f"state:{state_fips}",
                "key": key,
            },
            timeout=8,
        )
        if r.status_code == 200:
            rows = r.json()
            if len(rows) >= 2:
                vals = rows[1]
                return {
                    "county_label": vals[0],
                    "median_home_value": _safe_float(vals[1]),
                    "median_household_income": _safe_float(vals[2]),
                    "population": int(_safe_float(vals[3])),
                }
    except Exception:
        pass
    return None


def fetch_realie_property_optional(address: str, state: str, city: str = "", zipcode: str = "") -> Optional[Dict[str, Any]]:
    """
    Optional plug-and-play nationwide 180M+ parcel enrichment via Realie.ai when REALIE_API_KEY is set.
    Zero cost & instant no-op if REALIE_API_KEY is not configured.
    """
    api_key = os.environ.get("REALIE_API_KEY", "").strip()
    if not api_key or not address or not state:
        return None
    try:
        params = {"address": address, "state": state.upper()}
        if city:
            params["city"] = city
        if zipcode:
            params["zipCode"] = zipcode
        r = requests.get(
            "https://app.realie.ai/api/public/property/address",
            headers={"Authorization": api_key},
            params=params,
            timeout=10,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        prop = data.get("property") or data.get("data") or (data if isinstance(data, dict) and data.get("parcelId") else None)
        if not prop or not isinstance(prop, dict):
            return None
        return {
            "parcel": str(prop.get("parcelId") or prop.get("apn") or "").strip(),
            "owner": str(prop.get("ownerName") or prop.get("owner") or "").strip(),
            "mailing_address": str(prop.get("mailingAddress") or "").strip(),
            "land_val": _safe_float(prop.get("landValue") or prop.get("assessedLandValue")),
            "imp_val": _safe_float(prop.get("improvementValue") or prop.get("assessedImprovementValue")),
            "actual_val": _safe_float(prop.get("totalMarketValue") or prop.get("modelValue") or prop.get("assessedValue")),
            "assessed_val": _safe_float(prop.get("assessedValue") or prop.get("totalAssessedValue")),
            "acres": _safe_float(prop.get("acres")) or (_safe_float(prop.get("lotSize")) / 43560.0 if _safe_float(prop.get("lotSize")) > 50 else 0.0),
            "bldg_sqft": _safe_float(prop.get("buildingArea") or prop.get("sqft")),
            "year_built": str(prop.get("yearBuilt") or "").strip(),
            "sale_price": _safe_float(prop.get("transferPrice") or prop.get("lastSalePrice")),
            "sale_date": str(prop.get("transferDate") or prop.get("lastSaleDate") or "")[:10],
            "zoning": str(prop.get("zoning") or prop.get("landUse") or "").strip(),
            "legal": str(prop.get("legalDescription") or "").strip(),
            "data_source": "Realie.ai Nationwide Parcel API (3,143 Counties)",
        }
    except Exception:
        return None


# ==============================================================================
# 3. LIVE FREE STATEWIDE PARCEL GIS ADAPTERS (NC, WI, NJ, MN, IN, WV, VA)
# ==============================================================================

def _parse_arcgis_feature_for_state(state_code: str, feat: Dict[str, Any], geo_fallback: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Normalize a raw ArcGIS feature from any of the 7 verified statewide parcel layers."""
    a = feat.get("attributes") or {}
    geom = feat.get("geometry") or {}
    lat, lon, poly_ac, dims_str, min_side = _polygon_centroid_and_dims(geom)
    if (not lat or not lon) and geo_fallback:
        lat = geo_fallback.get("lat") or 0.0
        lon = geo_fallback.get("lon") or 0.0

    rec: Dict[str, Any] = {
        "state": state_code,
        "county": (geo_fallback or {}).get("county") or "County",
        "parcel": "N/A",
        "state_parcel_id": "",
        "situs_address": (geo_fallback or {}).get("street") or "",
        "city": (geo_fallback or {}).get("city") or "",
        "zip": (geo_fallback or {}).get("zip") or "",
        "owner": "See County Assessor",
        "mailing_address": "See County Assessor",
        "is_absentee": False,
        "land_val": 0.0,
        "imp_val": 0.0,
        "actual_val": 0.0,
        "assessed_val": 0.0,
        "total_billed": 0.0,
        "acres": poly_ac,
        "dims_ft": dims_str,
        "min_side_ft": min_side,
        "prop_type": "Real Property",
        "year_built": "",
        "sale_price": 0.0,
        "sale_date": "",
        "subdivision": "",
        "legal": "See County Assessor",
        "lat": lat,
        "lon": lon,
        "data_source": STATEWIDE_GIS_ENDPOINTS[state_code]["name"],
    }

    if state_code == "NC":
        rec["county"] = str(a.get("cntyname") or rec["county"]).title()
        rec["parcel"] = str(a.get("parno") or a.get("altparno") or a.get("nparno") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("nparno") or a.get("altparno") or "").strip()
        rec["situs_address"] = str(a.get("siteadd") or rec["situs_address"] or "Vacant Parcel").strip()
        rec["city"] = str(a.get("scity") or rec["city"]).title()
        rec["zip"] = str(a.get("szip") or rec["zip"]).strip()
        o1 = str(a.get("ownname") or "").strip()
        o2 = str(a.get("ownname2") or "").strip()
        rec["owner"] = f"{o1} / {o2}".strip(" /") if (o1 or o2) else "See County Assessor"
        m_parts = [str(a.get(k) or "").strip() for k in ("mailadd", "mcity", "mstate", "mzip") if a.get(k)]
        rec["mailing_address"] = ", ".join(m_parts) or "See County Assessor"
        rec["land_val"] = _safe_float(a.get("landval"))
        rec["imp_val"] = _safe_float(a.get("improvval"))
        rec["actual_val"] = _safe_float(a.get("parval")) or _safe_float(a.get("presentval")) or (rec["land_val"] + rec["imp_val"])
        rec["assessed_val"] = rec["actual_val"]
        rec["acres"] = round(_safe_float(a.get("gisacres")) or _safe_float(a.get("recareano")) or poly_ac, 3)
        rec["prop_type"] = str(a.get("parusedesc") or a.get("parusecode") or "Real Property").strip()
        rec["subdivision"] = str(a.get("subdivisio") or "").strip()
        rec["legal"] = str(a.get("legdecfull") or "See County Assessor").strip()
        rec["sale_date"] = str(a.get("saledatetx") or "")[:10]
        rec["year_built"] = str(a.get("structyear") or "").strip() if _safe_float(a.get("structyear")) > 1700 else ""

    elif state_code == "WI":
        rec["county"] = str(a.get("CONAME") or rec["county"]).title()
        rec["parcel"] = str(a.get("PARCELID") or a.get("TAXPARCELID") or a.get("STATEID") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("STATEID") or "").strip()
        rec["situs_address"] = str(a.get("SITEADRESS") or a.get("SITEADRESS_STAND") or rec["situs_address"] or "Vacant Parcel").strip()
        rec["city"] = str(a.get("PLACENAME") or rec["city"]).title()
        rec["zip"] = str(a.get("ZIPCODE") or rec["zip"]).strip()
        o1 = str(a.get("OWNERNME1") or "").strip()
        o2 = str(a.get("OWNERNME2") or "").strip()
        rec["owner"] = f"{o1} / {o2}".strip(" /") if (o1 or o2) else "See County Assessor"
        rec["mailing_address"] = str(a.get("PSTLADRESS") or "See County Assessor").strip()
        rec["land_val"] = _safe_float(a.get("LNDVALUE"))
        rec["imp_val"] = _safe_float(a.get("IMPVALUE"))
        rec["assessed_val"] = _safe_float(a.get("CNTASSDVALUE")) or (rec["land_val"] + rec["imp_val"])
        rec["actual_val"] = _safe_float(a.get("ESTFMKVALUE")) or rec["assessed_val"]
        rec["total_billed"] = _safe_float(a.get("NETPRPTA")) or _safe_float(a.get("GRSPRPTA"))
        rec["acres"] = round(_safe_float(a.get("GISACRES")) or _safe_float(a.get("ASSDACRES")) or _safe_float(a.get("DEEDACRES")) or poly_ac, 3)
        rec["prop_type"] = str(a.get("PROPCLASS") or "Real Property").strip()
        if _safe_float(a.get("LATITUDE")) and _safe_float(a.get("LONGITUDE")):
            rec["lat"] = round(_safe_float(a.get("LATITUDE")), 6)
            rec["lon"] = round(_safe_float(a.get("LONGITUDE")), 6)

    elif state_code == "NJ":
        rec["county"] = str(a.get("COUNTY") or rec["county"]).title()
        rec["parcel"] = str(a.get("PAMS_PIN") or a.get("GIS_PIN") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("GIS_PIN") or a.get("PAMS_PIN") or "").strip()
        rec["situs_address"] = str(a.get("PROP_LOC") or rec["situs_address"] or "Vacant Parcel").strip()
        rec["city"] = str(a.get("MUN_NAME") or rec["city"]).title()
        rec["zip"] = str(a.get("ZIP5") or a.get("ZIP_CODE") or rec["zip"]).strip()
        rec["owner"] = str(a.get("OWNER_NAME") or "See Municipal Assessor").strip()
        m_parts = [str(a.get(k) or "").strip() for k in ("ST_ADDRESS", "CITY_STATE", "ZIP_CODE") if a.get(k)]
        rec["mailing_address"] = ", ".join(m_parts) or "See Municipal Assessor"
        rec["land_val"] = _safe_float(a.get("LAND_VAL"))
        rec["imp_val"] = _safe_float(a.get("IMPRVT_VAL"))
        rec["assessed_val"] = _safe_float(a.get("NET_VALUE")) or (rec["land_val"] + rec["imp_val"])
        rec["actual_val"] = rec["assessed_val"]
        rec["total_billed"] = _safe_float(a.get("LAST_YR_TX"))
        rec["acres"] = round(_safe_float(a.get("CALC_ACRE")) or poly_ac, 3)
        rec["prop_type"] = f"Class {a.get('PROP_CLASS') or ''} {a.get('BLDG_DESC') or a.get('PROP_USE') or ''}".strip() or "Real Property"
        rec["year_built"] = str(a.get("YR_CONSTR") or "").strip() if _safe_float(a.get("YR_CONSTR")) > 1700 else ""
        rec["sale_price"] = _safe_float(a.get("SALE_PRICE"))
        rec["sale_date"] = str(a.get("DEED_DATE") or "")[:10]
        rec["deed_book"] = str(a.get("DEED_BOOK") or "").strip()
        rec["deed_page"] = str(a.get("DEED_PAGE") or "").strip()
        rec["legal"] = f"Block {a.get('PCLBLOCK') or 'N/A'}, Lot {a.get('PCLLOT') or 'N/A'} ({a.get('LAND_DESC') or ''})".strip()

    elif state_code == "MN":
        rec["county"] = str(a.get("co_name") or rec["county"]).title()
        rec["parcel"] = str(a.get("state_pin") or a.get("fips_pid_join") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("state_pin") or "").strip()
        s_parts = [str(a.get(k) or "").strip() for k in ("anumber", "st_pre_dir", "st_name", "st_pos_typ", "st_pos_dir") if a.get(k)]
        rec["situs_address"] = " ".join(s_parts) or rec["situs_address"] or "Vacant Parcel"
        rec["city"] = str(a.get("ctu_name") or rec["city"]).title()
        rec["zip"] = str(a.get("zip") or rec["zip"]).strip()
        rec["owner"] = str(a.get("ownership") or "See County Assessor (PRISM Redacted)").strip()
        rec["land_val"] = _safe_float(a.get("emv_land"))
        rec["imp_val"] = _safe_float(a.get("emv_bldg"))
        rec["actual_val"] = _safe_float(a.get("emv_total")) or (rec["land_val"] + rec["imp_val"])
        rec["assessed_val"] = rec["actual_val"]
        rec["acres"] = round(_safe_float(a.get("acres_poly")) or _safe_float(a.get("acres_deed")) or poly_ac, 3)
        rec["prop_type"] = str(a.get("useclass1") or "Real Property").strip()
        rec["year_built"] = str(a.get("year_built") or "").strip() if _safe_float(a.get("year_built")) > 1700 else ""

    elif state_code == "IN":
        rec["county"] = str(a.get("tax_county") or rec["county"]).title()
        rec["parcel"] = str(a.get("state_parcel_id") or a.get("parcel_id") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("state_parcel_id") or "").strip()
        rec["situs_address"] = str(a.get("prop_add") or a.get("dlgf_prop_address") or rec["situs_address"] or "Vacant Parcel").strip()
        rec["city"] = str(a.get("prop_city") or a.get("dlgf_prop_address_city") or rec["city"]).title()
        rec["zip"] = str(a.get("prop_zip") or a.get("dlgf_prop_address_zip") or rec["zip"]).strip()
        rec["prop_type"] = f"DLGF Class {a.get('dlgf_prop_class_code')}" if a.get("dlgf_prop_class_code") else "Real Property"
        if _safe_float(a.get("latitude")) and _safe_float(a.get("longitude")):
            rec["lat"] = round(_safe_float(a.get("latitude")), 6)
            rec["lon"] = round(_safe_float(a.get("longitude")), 6)
        if not rec["acres"] and _safe_float(a.get("SHAPE__Area")) > 0:
            # Web Mercator / meters^2 approximate fallback
            rec["acres"] = round(_safe_float(a.get("SHAPE__Area")) / 4046.86, 3) if poly_ac == 0 else poly_ac

    elif state_code == "WV":
        wv_c = str(a.get("COUNTY") or "").strip()
        if wv_c and not wv_c.isdigit():
            rec["county"] = wv_c.title()
        rec["parcel"] = str(a.get("CleanParcelID") or a.get("GISPID") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("GISPID") or "").strip()
        rec["situs_address"] = str(a.get("FullPhysicalAddress") or rec["situs_address"] or "Vacant Parcel").strip()
        rec["owner"] = str(a.get("FullOwnerName") or a.get("OWNER1") or "See County Assessor").strip()
        rec["mailing_address"] = str(a.get("FullOwnerAddress") or "See County Assessor").strip()
        rec["legal"] = str(a.get("FullLegalDescription") or a.get("IAS_LEGAL") or "See County Assessor").strip()
        rec["acres"] = round(_safe_float(a.get("CALC_ACRE")) or poly_ac, 3)

    elif state_code == "VA":
        rec["county"] = str(a.get("LOCALITY") or rec["county"]).title()
        rec["parcel"] = str(a.get("PARCELID") or a.get("VGIN_QPID") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("VGIN_QPID") or "").strip()

    elif state_code == "CT":
        raw_town = str(a.get("Town_Name") or a.get("Property_City") or rec["city"] or "").strip()
        disp_town = "Deep River" if raw_town.lower() == "deep_river" else ("Greenwich" if raw_town.lower() == "greenwhich" else raw_town.title())
        fips_str = str(a.get("FIPS") or "").strip()
        ct_county = CT_COUNTY_FIPS_MAP.get(fips_str[:5], disp_town or rec["county"])
        rec["county"] = ct_county
        rec["city"] = disp_town or str(a.get("Property_City") or rec["city"]).title()
        rec["parcel"] = str(a.get("Parcel_ID") or a.get("CAMA_Link") or "N/A").strip()
        rec["state_parcel_id"] = str(a.get("CAMA_Link") or a.get("Link") or "").strip()
        loc_raw = re.sub(r"\s+", " ", str(a.get("Location") or a.get("Location_1") or rec["situs_address"] or "Vacant Parcel")).strip()
        rec["situs_address"] = loc_raw or "Vacant Parcel"
        rec["zip"] = str(a.get("ZIP_CODE") or a.get("Property_Zip") or rec["zip"] or "").strip()[:10]
        o1 = str(a.get("Owner") or "").strip()
        o2 = str(a.get("Co_Owner") or "").strip()
        rec["owner"] = f"{o1} / {o2}".strip(" /") if (o1 or o2) else "See Town Assessor"
        m_st_zip = f"{str(a.get('Mailing_State') or '').strip()} {str(a.get('Mailing_Zip') or '').strip()}".strip()
        m_parts = [p for p in [str(a.get("Mailing_Address") or "").strip(), str(a.get("Mailing_City") or "").strip(), m_st_zip] if p and p.lower() != "none"]
        rec["mailing_address"] = ", ".join(m_parts) or "See Town Assessor"
        ass_tot = _safe_float(a.get("Assessed_Total"))
        ass_lnd = _safe_float(a.get("Assessed_Land"))
        ass_bld = _safe_float(a.get("Assessed_Building"))
        app_lnd = _safe_float(a.get("Appraised_Land"))
        app_bld = _safe_float(a.get("Appraised_Building")) + _safe_float(a.get("Appraised_Outbuilding"))
        # CT statutory assessment ratio is 70% of Fair Market Value when Appraised fields are blank
        rec["land_val"] = app_lnd if app_lnd > 0 else (round(ass_lnd / 0.7, 0) if ass_lnd > 0 else 0.0)
        rec["imp_val"] = app_bld if app_bld > 0 else (round(ass_bld / 0.7, 0) if ass_bld > 0 else 0.0)
        rec["assessed_val"] = ass_tot
        rec["actual_val"] = (app_lnd + app_bld) if (app_lnd + app_bld) > 0 else (round(ass_tot / 0.7, 0) if ass_tot > 0 else 0.0)
        rec["acres"] = round(_safe_float(a.get("Land_Acres")) or poly_ac, 3)
        z_str = str(a.get("Zone") or "").strip()
        u_str = str(a.get("State_Use_Description") or "").strip()
        rec["prop_type"] = " — ".join(p for p in [f"Zone {z_str}" if z_str else "", u_str] if p) or "Real Property"
        ayb = _safe_float(a.get("AYB")) or _safe_float(a.get("EYB"))
        rec["year_built"] = str(int(ayb)) if ayb > 1650 else ""
        rec["sale_price"] = _safe_float(a.get("Sale_Price"))
        sd_raw = str(a.get("Sale_Date") or "").strip()
        m_sd = re.match(r"^(\d{2})-(\d{2})-(\d{4})", sd_raw)
        rec["sale_date"] = f"{m_sd.group(3)}-{m_sd.group(1)}-{m_sd.group(2)}" if m_sd else sd_raw[:10]
        pbp = str(a.get("Prior_Book_Page") or "").strip()
        if pbp and ("/" in pbp or "-" in pbp):
            parts_bp = re.split(r"[/\-]", pbp, maxsplit=1)
            rec["deed_book"] = parts_bp[0].strip()
            rec["deed_page"] = parts_bp[1].strip() if len(parts_bp) > 1 else ""
        rec["legal"] = f"Town: {disp_town} | MBL: {rec['parcel']} | CAMA: {rec['state_parcel_id'] or 'N/A'}" + (f" | Deed Book/Pg: {pbp}" if pbp else "")

    # Clean duplicate "County" suffix (e.g. IndianaMap returns "Marion County")
    rec["county"] = re.sub(r"\s+(County|Parish|Borough)$", "", str(rec["county"] or "County").strip(), flags=re.I).strip() or "County"

    # Absentee check
    m_up = rec["mailing_address"].upper()
    s_up = rec["situs_address"].upper()
    if m_up and "SEE " not in m_up and s_up and s_up[:8] not in m_up:
        rec["is_absentee"] = True

    return rec


def _query_mn_prism_sql(geo_fallback: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """MnGeo PRISM FeatureServer/0 is an 87-county SQL attribute table (no spatial index)."""
    cfg = STATEWIDE_GIS_ENDPOINTS["MN"]
    county = re.sub(r"\s+County$", "", str(geo_fallback.get("county") or ""), flags=re.I).strip().replace("'", "").upper()
    street = str(geo_fallback.get("street") or "").strip().upper()
    if not county or not street:
        return None
    m_num = re.match(r"^(\d+)\s+(.+)$", street)
    if not m_num:
        return None
    anum = m_num.group(1)
    # Extract primary street core word (strip directional prefix/suffix & road type)
    st_words = [w for w in re.sub(r"[^A-Z0-9\s]", "", m_num.group(2)).split() if w not in ("N", "S", "E", "W", "NE", "NW", "SE", "SW", "ST", "AVE", "RD", "DR", "LN", "BLVD", "CT", "WAY", "PL", "CIR", "PKWY")]
    core = st_words[0] if st_words else ""
    where = f"UPPER(co_name) = '{county}' AND anumber = '{anum}'" + (f" AND UPPER(st_name) LIKE '%{core}%'" if core else "")
    try:
        r = requests.get(
            cfg["url"],
            params={
                "where": where,
                "outFields": "state_pin,fips_pid_join,anumber,st_pre_dir,st_name,st_pos_typ,st_pos_dir,zip,ctu_name,co_name,acres_poly,acres_deed,emv_land,emv_bldg,emv_total,useclass1,year_built,ownership",
                "returnGeometry": "false",
                "resultRecordCount": 3,
                "f": "json",
            },
            timeout=cfg["timeout"],
        )
        feats = r.json().get("features") or []
        if feats:
            return _parse_arcgis_feature_for_state("MN", feats[0], geo_fallback=geo_fallback)
    except Exception:
        pass
    return None


def _query_ct_cama_street_sql(raw_query: str, geo_fallback: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    Exact SQL address lookup on Connecticut's 169-town CAMA layer before spatial point-intersect.
    Prevents U.S. Census street-range geocoder drift (e.g. '50 Erwin Pl New Britain CT' landing on '42 ERWIN PL'!).
    """
    cfg = STATEWIDE_GIS_ENDPOINTS.get("CT")
    if not cfg:
        return None
    q_up = re.sub(r"\s+", " ", str(raw_query or "").upper()).strip()
    street_src = str((geo_fallback or {}).get("street") or "").strip().upper() or q_up
    m_st = re.match(r"^(\d+)\s+([A-Z0-9\s]+?)(?:,|$)", street_src)
    if not m_st:
        m_st = re.search(r"\b(\d{1,6})\s+([A-Z][A-Z0-9]+(?:\s+[A-Z0-9]+)?)", q_up)
    if not m_st:
        return None
    house_num = m_st.group(1).strip()
    raw_street_words = [w for w in m_st.group(2).strip().split() if w not in ("ST", "STREET", "RD", "ROAD", "AVE", "AVENUE", "DR", "DRIVE", "LN", "LANE", "PL", "PLACE", "CT", "COURT", "CIR", "WAY", "BLVD", "TER", "PKWY", "HWY", "EXT", "N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST")]
    street_core = (raw_street_words[0] if raw_street_words else m_st.group(2).split()[0]).replace("'", "").strip()
    if len(street_core) < 3:
        return None

    # Resolve CT town name from geo_fallback city OR explicit town name inside raw_query
    town_sql = ""
    city_cand = re.sub(r"[^A-Z\s]", "", str((geo_fallback or {}).get("city") or "").upper()).strip()
    if city_cand in CT_TOWN_ALIASES:
        town_sql = CT_TOWN_ALIASES[city_cand]
    if not town_sql:
        for alias in sorted(CT_TOWN_ALIASES.keys(), key=len, reverse=True):
            if len(alias) >= 4 and re.search(rf"\b{re.escape(alias)}\b", q_up):
                town_sql = CT_TOWN_ALIASES[alias]
                break
    if not town_sql:
        return None

    where = f"UPPER(Town_Name) = '{town_sql.upper().replace(chr(39), '')}' AND UPPER(Location) LIKE '{house_num} %{street_core}%'"
    try:
        r = requests.get(
            cfg["url"],
            params={
                "where": where,
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "resultRecordCount": 10,
                "f": "json",
            },
            timeout=cfg["timeout"],
        )
        feats = r.json().get("features") or []
        if not feats:
            return None
        parsed = [_parse_arcgis_feature_for_state("CT", f, geo_fallback=geo_fallback) for f in feats]
        # Prefer exact house number + matching street core
        for p in parsed:
            loc_u = str(p.get("situs_address") or "").strip().upper()
            if re.match(rf"^{re.escape(house_num)}\b", loc_u) and street_core in loc_u:
                return p
        return parsed[0]
    except Exception:
        return None


def fetch_ct_owner_other_parcels(town_sql: str, owner_name: str, exclude_apn: str = "") -> List[Dict[str, Any]]:
    """Fast town-scoped lookup of other CT parcels held by the same owner (detects adjacent/multi-lot holdings!)."""
    cfg = STATEWIDE_GIS_ENDPOINTS.get("CT")
    if not cfg or not town_sql or not owner_name:
        return []
    ow_clean = re.sub(r"[^A-Z0-9\s]", "", str(owner_name).upper()).strip()
    tokens = [t for t in ow_clean.split() if len(t) >= 2][:2]
    if not tokens:
        return []
    like_pat = "%" + "%".join(tokens) + "%"
    excl = str(exclude_apn or "").strip().upper()
    try:
        r = requests.get(
            cfg["url"],
            params={
                "where": f"UPPER(Town_Name) = '{town_sql.upper().replace(chr(39), '')}' AND UPPER(Owner) LIKE '{like_pat}'",
                "outFields": "Parcel_ID,Location,Owner,Mailing_Address,Mailing_City,Mailing_State,Appraised_Land,Appraised_Building,Zone,Land_Acres,Sale_Date,Sale_Price",
                "returnGeometry": "false",
                "resultRecordCount": 15,
                "f": "json",
            },
            timeout=10,
        )
        out = []
        for ft in (r.json().get("features") or []):
            a = ft.get("attributes") or {}
            pid = str(a.get("Parcel_ID") or "").strip()
            if excl and pid.upper() == excl:
                continue
            out.append({
                "apn": pid,
                "address": str(a.get("Location") or "").strip(),
                "owner": str(a.get("Owner") or "").strip(),
                "appraised_land": _safe_float(a.get("Appraised_Land")),
                "appraised_bldg": _safe_float(a.get("Appraised_Building")),
                "zone": str(a.get("Zone") or "").strip(),
                "sale_price": _safe_float(a.get("Sale_Price")),
                "sale_date": str(a.get("Sale_Date") or "")[:10],
            })
        return out
    except Exception:
        return []


STATEWIDE_SQL_ADDR_SCHEMA: Dict[str, Dict[str, str]] = {
    "NC": {"county": "cntyname", "addr": "siteadd", "city": "scity"},
    "WI": {"county": "CONAME", "addr": "SITEADRESS", "city": "PLACENAME"},
    "NJ": {"county": "COUNTY", "addr": "PROP_LOC", "city": "MUN_NAME"},
    "IN": {"county": "tax_county", "addr": "prop_add", "city": "prop_city"},
    "WV": {"county": "", "addr": "FullPhysicalAddress", "city": ""},
}


def _query_statewide_gis_street_sql(state_code: str, geo_fallback: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Exact county-indexed SQL street-address lookup for NC, WI, NJ, IN, WV before trusting Census spatial intersect.
    Eliminates 100m-300m Census street-range geocoder drift in rural & new subdivisions
    (e.g. '1919 FUNNY CIDE DR, Waxhaw NC' drifting 177m onto '10000 STRIKE THE GOLD LN'!).
    """
    schema = STATEWIDE_SQL_ADDR_SCHEMA.get(state_code)
    cfg = STATEWIDE_GIS_ENDPOINTS.get(state_code)
    if not schema or not cfg or not geo_fallback:
        return None

    street_src = str(geo_fallback.get("street") or "").strip().upper()
    m_st = re.match(r"^(\d+)\s+([A-Z0-9\s]+?)(?:,|$)", street_src)
    if not m_st:
        return None
    house_num = m_st.group(1).strip()
    stop_words = {
        "ST", "STREET", "RD", "ROAD", "AVE", "AVENUE", "DR", "DRIVE", "LN", "LANE",
        "PL", "PLACE", "CT", "COURT", "CIR", "WAY", "BLVD", "TER", "PKWY", "HWY",
        "TRL", "TRAIL", "EXT", "N", "S", "E", "W", "NE", "NW", "SE", "SW",
        "NORTH", "SOUTH", "EAST", "WEST",
    }
    words = [w.replace("'", "") for w in m_st.group(2).strip().split() if w not in stop_words and len(w) >= 3]
    if not words:
        return None
    street_core = words[0]
    street_second = words[1] if len(words) > 1 else ""

    county_clean = re.sub(r"\s+(COUNTY|PARISH|BOROUGH|CITY)$", "", str(geo_fallback.get("county") or "").upper()).replace("'", "").strip()
    city_clean = str(geo_fallback.get("city") or "").upper().replace("'", "").strip()

    clauses = []
    if schema["county"] and county_clean:
        clauses.append(f"UPPER({schema['county']}) = '{county_clean}'")
    addr_col = schema["addr"]
    if street_second:
        clauses.append(f"UPPER({addr_col}) LIKE '{house_num}%{street_core}%{street_second}%'")
    else:
        clauses.append(f"UPPER({addr_col}) LIKE '{house_num}%{street_core}%'")

    where = " AND ".join(clauses)
    try:
        r = requests.get(
            cfg["url"],
            params={
                "where": where,
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "resultRecordCount": 10,
                "f": "json",
            },
            timeout=10,
        )
        feats = r.json().get("features") or []
        if not feats and street_second:
            # Retry with just primary street core if second word was abbreviated
            clauses[-1] = f"UPPER({addr_col}) LIKE '{house_num}%{street_core}%'"
            r = requests.get(
                cfg["url"],
                params={
                    "where": " AND ".join(clauses),
                    "outFields": "*",
                    "returnGeometry": "true",
                    "outSR": "4326",
                    "resultRecordCount": 10,
                    "f": "json",
                },
                timeout=10,
            )
            feats = r.json().get("features") or []
        if not feats:
            return None
        parsed = [_parse_arcgis_feature_for_state(state_code, f, geo_fallback=geo_fallback) for f in feats]
        # Exact house number + street core + city match first
        for p in parsed:
            loc_u = str(p.get("situs_address") or "").strip().upper()
            p_city = str(p.get("city") or "").strip().upper()
            if re.match(rf"^{re.escape(house_num)}\b", loc_u) and street_core in loc_u:
                if (not city_clean) or (not p_city) or (city_clean in p_city) or (p_city in city_clean):
                    return p
        for p in parsed:
            loc_u = str(p.get("situs_address") or "").strip().upper()
            if re.match(rf"^{re.escape(house_num)}\b", loc_u) and street_core in loc_u:
                return p
        return None
    except Exception:
        return None


def query_statewide_gis_by_point(state_code: str, lat: float, lon: float, geo_fallback: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    Query any of the verified live statewide parcel GIS services:
      - MN PRISM: fast SQL lookup by county + house number + street core (non-spatial table)
      - CT / NC / WI / NJ / IN / WV: exact county/town-indexed SQL house-number + street-core lookup FIRST
        (completely eliminates 100m-300m Census street-range geocoder drift onto neighbor streets!)
      - Spatial point-intersect fallback (0m -> 60m buffer) requiring exact house-number + street-core match when known.
    """
    cfg = STATEWIDE_GIS_ENDPOINTS.get(state_code)
    if not cfg:
        return None
    if state_code == "MN":
        return _query_mn_prism_sql(geo_fallback or {}) if geo_fallback else None
    if state_code == "CT" and geo_fallback:
        ct_sql_hit = _query_ct_cama_street_sql(
            f"{geo_fallback.get('street', '')} {geo_fallback.get('city', '')}",
            geo_fallback=geo_fallback,
        )
        if ct_sql_hit:
            return ct_sql_hit
    if state_code in STATEWIDE_SQL_ADDR_SCHEMA and geo_fallback:
        sql_hit = _query_statewide_gis_street_sql(state_code, geo_fallback)
        if sql_hit:
            return sql_hit
    if not (lat and lon):
        return None

    target_street = str((geo_fallback or {}).get("street") or "").strip().upper()
    target_num = (re.match(r"^(\d+)", target_street).group(1) if re.match(r"^(\d+)", target_street) else "")
    st_words = [w for w in re.sub(r"^\d+\s+", "", target_street).split() if len(w) >= 3 and w not in ("ST", "RD", "AVE", "DR", "LN", "PL", "CT", "WAY", "BLVD", "NORTH", "SOUTH", "EAST", "WEST")]
    target_core = st_words[0] if st_words else ""

    fallback_zero_hit: Optional[Dict[str, Any]] = None
    for dist_m in (0, 60):
        try:
            params = {
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "resultRecordCount": 1 if dist_m == 0 else 10,
                "f": "json",
            }
            if dist_m > 0:
                params["distance"] = dist_m
                params["units"] = "esriSRUnit_Meter"
            r = requests.get(cfg["url"], params=params, timeout=cfg["timeout"])
            feats = r.json().get("features") or []
            if not feats:
                continue
            parsed = [_parse_arcgis_feature_for_state(state_code, f, geo_fallback=geo_fallback) for f in feats]
            if target_num:
                for p in parsed:
                    loc_u = str(p.get("situs_address") or "").strip().upper()
                    if re.match(rf"^{re.escape(target_num)}\b", loc_u) and ((not target_core) or (target_core in loc_u)):
                        return p
                # On dist_m == 0, if the single returned polygon has a DIFFERENT house number/street (geocoder drift!),
                # save it as fallback and keep going to the 60m buffer pass to find the true house number!
                if dist_m == 0 and parsed:
                    fallback_zero_hit = parsed[0]
                    continue
            elif len(parsed) == 1:
                return parsed[0]
            parsed.sort(key=lambda p: _haversine_miles(lat, lon, p["lat"], p["lon"]))
            return parsed[0]
        except Exception:
            continue
    return fallback_zero_hit


def query_ct_cama_mbl(mbl: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Query official 2026 Connecticut 169-town CAMA & Parcel API by Town + Map/Block/Lot (supports 3-part M:B:L and 2-part M:B)."""
    cfg = STATEWIDE_GIS_ENDPOINTS["CT"]
    town_sql = (mbl.get("town_sql") or "").replace("'", "").strip()
    mp = (mbl.get("map") or "").replace("'", "").strip().upper()
    bk = (mbl.get("block") or "").replace("'", "").strip().upper()
    lt = (mbl.get("lot") or "").replace("'", "").strip().upper()
    if not (mp and (lt or bk)):
        return None

    mp_s = mp.lstrip("0") or mp
    bk_s = (bk.lstrip("0") or bk) if bk else ""
    lt_s = (lt.lstrip("0") or lt) if lt else ""
    town_clause = f"UPPER(Town_Name) = '{town_sql.upper()}' AND " if town_sql else ""

    parts = [p for p in (mp_s, bk_s, lt_s) if p]
    like_pat = "%" + "%".join(parts) + "%"
    target_nums = [int(x) for x in parts if x.isdigit()]
    exact_space_id = " ".join(parts)
    exact_dash_id = "-".join(parts)

    # Combine exact equality candidates into 1 fast query, and LIKE candidates into 1 fast query (max 2 HTTP calls!)
    exact_ors = [
        f"UPPER(Parcel_ID) = '{exact_space_id}'",
        f"UPPER(Parcel_ID) = '{exact_dash_id}'",
    ]
    like_ors = [
        f"UPPER(Parcel_ID) LIKE '{like_pat}'",
    ]
    # CT Street-Block + Lot CAMA schemas (e.g. Glastonbury Link='53200018W'/'10400009F', Manchester PID='564500131')
    if town_clause and bk and lt and len(bk) >= 3 and bk.isdigit():
        lt_alnum = re.sub(r"[^A-Z0-9]", "", lt)
        lt_nodir = re.sub(r"^[NSEW](?=\d)", "", lt_alnum)
        lt_core = lt_nodir.lstrip("0") or lt_nodir
        if lt_core:
            exact_ors.append(f"UPPER(Link) = '{bk}{lt_nodir}'")
            exact_ors.append(f"UPPER(Parcel_ID) = '{bk}{lt_nodir}'")
            like_ors.append(f"UPPER(Link) LIKE '{bk}%{lt_core}'")
            like_ors.append(f"UPPER(Parcel_ID) LIKE '{bk}%{lt_core}'")

    where_candidates = [
        f"{town_clause}(" + " OR ".join(exact_ors) + ")",
        f"{town_clause}(" + " OR ".join(like_ors) + ")",
    ]
    for wc in where_candidates:
        try:
            r = requests.get(
                cfg["url"],
                params={
                    "where": wc,
                    "outFields": "*",
                    "returnGeometry": "true",
                    "outSR": "4326",
                    "resultRecordCount": 20,
                    "f": "json",
                },
                timeout=10,
            )
            feats = r.json().get("features") or []
            if not feats:
                continue

            def _score_ct(ft):
                pid = str((ft.get("attributes") or {}).get("Parcel_ID") or "").strip().upper()
                pid_norm = re.sub(r"[\s\-/]+", " ", pid)
                if pid_norm == exact_space_id:
                    return -1
                toks = [t.lstrip("0") or t for t in re.split(r"[\s\-/]+", pid) if t]
                if toks == parts:
                    return 0
                nums = [int(x) for x in re.findall(r"\d+", pid)]
                if target_nums and nums == target_nums:
                    return 1
                if target_nums and len(nums) >= len(target_nums) and nums[:len(target_nums)] == target_nums:
                    return 2
                return 3 + abs(len(pid) - len(exact_space_id))

            feats.sort(key=_score_ct)
            return _parse_arcgis_feature_for_state("CT", feats[0])
        except Exception:
            continue
    return None


def _build_apn_variants(clean: str) -> Dict[str, Any]:
    """
    Build normalized APN/PIN lookup variants for statewide GIS layers so dashed, spaced,
    dotted, underscored, or un-punctuated parcel IDs match seamlessly across states
    (e.g. NC '09-204-037' -> '09204037', NJ '0102-101-5' -> '0102_101_5', WV/IN/VA/WI/CT).
    """
    raw = str(clean or "").replace("'", "").strip().upper()
    compact = re.sub(r"[\-\s\._/]+", "", raw)
    parts = [p for p in re.split(r"[\-\s\._/]+", raw) if p]

    exact: List[str] = []
    for cand in [
        raw,
        compact,
        "-".join(parts) if len(parts) >= 2 else "",
        " ".join(parts) if len(parts) >= 2 else "",
        "_".join(parts) if len(parts) >= 2 else "",
        ".".join(parts) if len(parts) >= 2 else "",
    ]:
        if cand and cand not in exact:
            exact.append(cand)

    # Leading-zero-trimmed dashed/spaced variants (common in VA/CT/NJ county rolls)
    if len(parts) >= 2:
        no_lz = [p.lstrip("0") or p for p in parts]
        if no_lz != parts and sum(len(x) for x in no_lz) >= 4:
            for cand in ("-".join(no_lz), " ".join(no_lz), "_".join(no_lz)):
                if cand and cand not in exact:
                    exact.append(cand)

    digit_cnt = sum(c.isdigit() for c in compact)
    like_pat = "%".join(parts) if (len(parts) >= 2 and digit_cnt >= 5) else ""
    is_pure_punct_id = bool(re.match(r"^[A-Z0-9\-\._/]+$", raw)) and digit_cnt >= 4 and (" " not in raw)
    return {
        "raw": raw,
        "compact": compact,
        "parts": parts,
        "exact": exact,
        "like_pat": like_pat,
        "is_pure_punct_id": is_pure_punct_id,
    }


def _sql_in_list(vals: List[str]) -> str:
    safe = [v.replace("'", "") for v in vals if v]
    return ", ".join(f"'{v}'" for v in safe)


def query_statewide_gis_by_apn_or_text(state_code: str, token: str) -> Optional[Dict[str, Any]]:
    """Direct APN (dash/space/dot/underscore normalized), CT Map/Block/Lot, or street-address query on the 8 statewide GIS layers."""
    cfg = STATEWIDE_GIS_ENDPOINTS.get(state_code)
    if not cfg or not token:
        return None
    if state_code == "CT":
        mbl = parse_ct_mbl_query(token)
        if mbl:
            hit = query_ct_cama_mbl(mbl)
            if hit:
                return hit
    clean = token.replace("'", "").strip().upper()
    if not clean:
        return None

    # Map each statewide GIS layer: (primary_str_col, secondary_str_cols, addr_col, suffix_str_col, numeric_id_col)
    # Verified live against all 8 ArcGIS REST schemas (VA VGIN_QPID is esriFieldTypeDouble, NOT string!)
    apn_schema = {
        "NC": ("parno", ["altparno", "nparno"], "siteadd", "nparno", ""),
        "WI": ("PARCELID", ["TAXPARCELID", "STATEID"], "SITEADRESS", "STATEID", ""),
        "NJ": ("PAMS_PIN", ["GIS_PIN"], "PROP_LOC", "", ""),
        "MN": ("state_pin", ["fips_pid_join"], "", "fips_pid_join", ""),
        "IN": ("state_parcel_id", ["parcel_id"], "prop_add", "", ""),
        "WV": ("CleanParcelID", ["GISPID"], "FullPhysicalAddress", "GISPID", ""),
        "VA": ("PARCELID", [], "", "", "VGIN_QPID"),
        "CT": ("Parcel_ID", ["CAMA_Link", "Link"], "Location", "CAMA_Link", ""),
    }
    schema_entry = apn_schema.get(state_code)
    if not schema_entry:
        return None
    primary_col, sec_cols, addr_col, suffix_col, num_col = schema_entry

    # If caller passed a street address (e.g. Step C fallback "1919 FUNNY CIDE DR"), NEVER run APN queries against 5M-row parcel ID columns!
    is_street_text = bool(
        re.match(r"^\d+\s+[A-Z]{2,}", clean)
        or re.search(r"\b(ST|STREET|AVE|AVENUE|RD|ROAD|DR|DRIVE|LN|LANE|BLVD|CT|COURT|WAY|PL|PLACE|CIR|HWY|PKWY|TRL)\b", clean)
    )

    v = _build_apn_variants(clean)
    exact_sql = _sql_in_list(v["exact"])
    compact = v["compact"]
    like_pat = v["like_pat"]
    is_pure_id = v["is_pure_punct_id"]

    where_clauses: List[str] = []
    if not is_street_text:
        # Stage 1a: Indexed primary-column exact match (avoids UPPER() index-bypass -> ~3x faster on NC/NJ/VA!)
        if num_col and compact.isdigit() and len(compact) >= 10:
            where_clauses.append(f"{primary_col} IN ({exact_sql}) OR {num_col} = {int(compact)}")
        else:
            where_clauses.append(f"{primary_col} IN ({exact_sql})")

        # Stage 1b: Secondary APN columns + case-insensitive fallback (ONLY if Stage 1a returns 0 hits)
        sec_ors: List[str] = []
        if any(ch.isalpha() for ch in compact):
            sec_ors.append(f"UPPER({primary_col}) IN ({exact_sql})")
        for c in sec_cols:
            sec_ors.append(f"UPPER({c}) IN ({exact_sql})")
        if sec_ors:
            where_clauses.append(" OR ".join(sec_ors))

        # Stage 2: Pattern / FIPS-suffix fallback ONLY if Stage 1 exact match returns 0 hits
        fallback_ors: List[str] = []
        if like_pat:
            fallback_ors.append(f"UPPER({primary_col}) LIKE '{like_pat}'")
            if sec_cols:
                fallback_ors.append(f"UPPER({sec_cols[0]}) LIKE '{like_pat}'")
        if suffix_col and len(compact) >= 5:
            if state_code == "NC":
                fallback_ors.append(f"UPPER({suffix_col}) LIKE '%_{compact}'")
            else:
                fallback_ors.append(f"UPPER({suffix_col}) LIKE '%{compact}'")
        if fallback_ors:
            where_clauses.append(" OR ".join(fallback_ors))

    # Stage 3: Street prefix fallback (skip when token is clearly a pure numeric/punctuated APN)
    if addr_col and not is_pure_id:
        where_clauses.append(f"UPPER({addr_col}) LIKE '{clean[:24]}%'")

    for wc in where_clauses:
        try:
            r = requests.get(
                cfg["url"],
                params={
                    "where": wc,
                    "outFields": "*",
                    "returnGeometry": "true",
                    "outSR": "4326",
                    "resultRecordCount": 8,
                    "f": "json",
                },
                timeout=cfg["timeout"],
            )
            feats = r.json().get("features") or []
            if not feats:
                continue
            parsed = [_parse_arcgis_feature_for_state(state_code, f) for f in feats]
            if len(parsed) > 1 and compact:
                def _apn_rank(p: Dict[str, Any]) -> tuple:
                    p_raw = str(p.get("parcel") or "").strip().upper()
                    p_cmp = re.sub(r"[\-\s\._/]+", "", p_raw)
                    s_cmp = re.sub(r"[\-\s\._/]+", "", str(p.get("state_parcel_id") or "").strip().upper())
                    if p_raw == clean or p_cmp == compact:
                        return (0, len(p_cmp))
                    if s_cmp == compact or s_cmp.endswith(compact):
                        return (1, len(p_cmp))
                    return (2, abs(len(p_cmp) - len(compact)))
                parsed.sort(key=_apn_rank)
            return parsed[0]
        except Exception:
            continue
    return None


def fetch_statewide_gis_comps(subj: Dict[str, Any]) -> Dict[str, Any]:
    """
    Pull live comps for NC, WI, NJ, and MN directly from their free statewide GIS!
      - NJ returns REAL RECORDED DEED SALES (SALE_PRICE + DEED_DATE)!
      - NC & WI return fast compact-field spatial radius comps + nearby built homes!
      - MN returns fast SQL city/county EMV comps from MnGeo PRISM!
    """
    st = str(subj.get("state") or "").upper()
    lat = float(subj.get("lat") or 0.0)
    lon = float(subj.get("lon") or 0.0)
    cfg = STATEWIDE_GIS_ENDPOINTS.get(st)
    if not cfg or st not in ("NC", "WI", "NJ", "MN", "CT"):
        return {
            "sold_comps": [],
            "assessed_comps": [],
            "nearby_homes": [],
            "radius_miles": 0,
            "source": "Nationwide Geocoder + Zillow/Redfin/Realie Hook",
        }

    subj_apn = str(subj.get("apn") or "").upper()
    is_vacant = bool(subj.get("is_vacant", True))
    subj_ac = float(subj.get("acres") or 0.0)
    subj_val = float(subj.get("county_val") or 0.0)
    subj_zone_up = str(subj.get("zoning") or "").upper()
    subj_is_res = bool(re.search(r"\bRES\b|\bRESIDENTIAL\b|\bZONE\s+R[\-\d]|\bR[\-\d]\b|\b100\b", subj_zone_up)) and not any(k in subj_zone_up for k in ("COMM", "IND", "EXEMPT", "RETAIL", "OFFICE", "WAREHOUSE"))
    comm_ind_tokens = ("COMM", "IND ", "INDUSTRIAL", "BUSINESS", "RETAIL", "OFFICE", "WAREHOUSE", "EXEMPT", "MUNICIPAL", "ZONE B-", "ZONE M-", "ZONE I-", "ZONE C-", "CLASS 4A", "CLASS 4B", "CLASS 15")

    def _is_recent_sale(sale_date_str: str, min_year: int = 2023) -> bool:
        """Reject stale pre-2023 historical sales (e.g. 1998/2004/2012) so comps reflect current market pricing."""
        s = str(sale_date_str or "").strip()
        if not s or s.lower() in ("recorded", "live gis roll", "n/a"):
            return True
        m_yr = re.search(r"(19\d{2}|20\d{2})", s)
        if not m_yr:
            return True
        return int(m_yr.group(1)) >= min_year

    def _is_compatible_comp(comp_ac: float, comp_zone: str, comp_price: float, comp_val: float, sale_date: str = "") -> bool:
        if sale_date and not _is_recent_sale(sale_date):
            return False
        cz = str(comp_zone or "").upper()
        if subj_is_res and any(tok in cz for tok in comm_ind_tokens):
            return False
        if subj_ac > 0 and comp_ac > 0:
            lo_ac = max(0.02, subj_ac * 0.22)
            hi_ac = max(2.0, subj_ac * 4.0)
            if comp_ac < lo_ac or comp_ac > hi_ac:
                return False
        if subj_val >= 5000 and comp_price > 0:
            if comp_price > subj_val * 3.0 or comp_price < subj_val * 0.20:
                return False
        if comp_val >= 5000 and comp_price > comp_val * 3.5:
            return False
        return True

    sold_comps: List[Dict[str, Any]] = []
    assessed_comps: List[Dict[str, Any]] = []
    nearby_homes: List[Dict[str, Any]] = []
    used_mi = 0.5

    # MN PRISM uses SQL city/county query (non-spatial table)
    if st == "MN":
        co = str(subj.get("county") or "").replace("'", "").upper()
        city = str(subj.get("city") or "").replace("'", "").upper()
        if co:
            w = f"UPPER(co_name) = '{co}' AND emv_total > 1500" + (f" AND UPPER(ctu_name) = '{city}'" if city else "")
            try:
                r = requests.get(
                    cfg["url"],
                    params={
                        "where": w,
                        "outFields": "state_pin,anumber,st_name,ctu_name,co_name,acres_poly,emv_land,emv_bldg,emv_total,useclass1",
                        "returnGeometry": "false",
                        "resultRecordCount": 30,
                        "f": "json",
                    },
                    timeout=10,
                )
                for ft in (r.json().get("features") or []):
                    p = _parse_arcgis_feature_for_state("MN", ft)
                    apn = p["parcel"].upper()
                    if not apn or apn == subj_apn:
                        continue
                    tot, lnd, imp, ac = p["actual_val"], p["land_val"], p["imp_val"], p["acres"]
                    if imp >= 40000 and tot >= 60000:
                        nearby_homes.append({"apn": apn, "address": p["situs_address"], "total_val": tot, "imp_val": imp, "acres": ac, "distance_mi": 0.0})
                    if is_vacant and imp > 5000:
                        continue
                    if (not is_vacant) and imp < 15000:
                        continue
                    val_basis = lnd if (is_vacant and lnd > 0) else tot
                    assessed_comps.append({
                        "apn": apn, "address": p["situs_address"], "city": p["city"], "acres": ac,
                        "price": val_basis, "price_per_acre": round(val_basis / ac, 0) if ac > 0 else 0.0,
                        "sale_date": "MN PRISM Roll", "county_val": tot, "zoning": p["prop_type"],
                        "distance_mi": 0.0, "comp_type": "MN PRISM City/County EMV Comp",
                    })
            except Exception:
                pass
        nearby_homes.sort(key=lambda x: -x["total_val"])
        return {
            "sold_comps": [],
            "assessed_comps": assessed_comps[:8],
            "nearby_homes": nearby_homes[:6],
            "radius_miles": 0.0,
            "source": cfg["name"],
        }

    if not (lat and lon):
        return {"sold_comps": [], "assessed_comps": [], "nearby_homes": [], "radius_miles": 0, "source": cfg["name"]}

    compact_fields = {
        "NC": "parno,siteadd,scity,cntyname,gisacres,landval,improvval,parval,parusedesc",
        "WI": "PARCELID,SITEADRESS,PLACENAME,CONAME,GISACRES,LNDVALUE,IMPVALUE,ESTFMKVALUE,CNTASSDVALUE,PROPCLASS,LATITUDE,LONGITUDE",
        "NJ": "PAMS_PIN,PROP_LOC,MUN_NAME,COUNTY,CALC_ACRE,LAND_VAL,IMPRVT_VAL,NET_VALUE,SALE_PRICE,DEED_DATE,PROP_CLASS,PROP_USE",
        "CT": "Parcel_ID,Location,Town_Name,Property_City,FIPS,Land_Acres,Appraised_Land,Appraised_Building,Appraised_Outbuilding,Assessed_Total,Assessed_Land,Assessed_Building,Sale_Price,Sale_Date,Zone,State_Use_Description",
    }

    for dist_m, dist_mi in [(650, 0.4), (1609, 1.0)]:
        used_mi = dist_mi
        try:
            r = requests.get(
                cfg["url"],
                params={
                    "geometry": f"{lon},{lat}",
                    "geometryType": "esriGeometryPoint",
                    "inSR": "4326",
                    "distance": dist_m,
                    "units": "esriSRUnit_Meter",
                    "spatialRel": "esriSpatialRelIntersects",
                    "outFields": compact_fields[st],
                    "returnGeometry": "false" if st == "WI" else "true",
                    "maxAllowableOffset": 0.0003,
                    "outSR": "4326",
                    "resultRecordCount": 35,
                    "f": "json",
                },
                timeout=9,
            )
            feats = r.json().get("features") or []
            seen = set()
            for ft in feats:
                p = _parse_arcgis_feature_for_state(st, ft)
                apn = p["parcel"].upper()
                if not apn or apn == subj_apn or apn in seen:
                    continue
                seen.add(apn)
                dist = _haversine_miles(lat, lon, p["lat"], p["lon"])
                ac = p["acres"]
                tot = p["actual_val"]
                lnd = p["land_val"]
                imp = p["imp_val"]
                sp = p["sale_price"]

                if imp >= 40000 and tot >= 60000:
                    nearby_homes.append({
                        "apn": apn,
                        "address": p["situs_address"],
                        "total_val": tot,
                        "imp_val": imp,
                        "acres": ac,
                        "distance_mi": dist,
                    })

                if st in ("NJ", "CT") and sp >= 5000:
                    if is_vacant and imp > 25000:
                        pass
                    elif _is_compatible_comp(ac, p["prop_type"], sp, tot, sale_date=p["sale_date"]):
                        sold_comps.append({
                            "apn": apn,
                            "address": p["situs_address"],
                            "city": p["city"] or subj.get("city", ""),
                            "acres": ac,
                            "price": sp,
                            "price_per_acre": round(sp / ac, 0) if ac > 0 else 0.0,
                            "sale_date": p["sale_date"] or "Recorded",
                            "county_val": tot,
                            "zoning": p["prop_type"],
                            "distance_mi": dist,
                            "comp_type": "NJGIN Recorded Deed Sale" if st == "NJ" else "CT CAMA Recorded Deed Sale",
                        })

                if tot >= 1500:
                    if is_vacant and imp > 5000:
                        continue
                    if (not is_vacant) and imp < 15000:
                        continue
                    val_basis = (lnd if (is_vacant and lnd > 0) else tot)
                    if not _is_compatible_comp(ac, p["prop_type"], val_basis, tot):
                        continue
                    assessed_comps.append({
                        "apn": apn,
                        "address": p["situs_address"],
                        "city": p["city"] or subj.get("city", ""),
                        "acres": ac,
                        "price": val_basis,
                        "price_per_acre": round(val_basis / ac, 0) if ac > 0 else 0.0,
                        "sale_date": "Live GIS Roll",
                        "county_val": tot,
                        "zoning": p["prop_type"],
                        "distance_mi": dist,
                        "comp_type": f"{st} Statewide GIS Valuation Comp",
                    })

            if len(sold_comps) >= 4 or len(assessed_comps) >= 5:
                break
        except Exception:
            continue

    # Same-town apples-to-apples SQL boost for CT vacant residential lots when immediate radius is mixed-zoning
    if st == "CT" and is_vacant and len(sold_comps) < 3:
        town_q = str(subj.get("city") or "").strip().replace("'", "")
        town_sql = CT_TOWN_ALIASES.get(town_q.upper(), town_q)
        if town_sql:
            try:
                use_filter = "UPPER(State_Use_Description) LIKE '%RES%VAC%'" if subj_is_res else "Assessed_Building = 0"
                w_ct = f"UPPER(Town_Name) = '{town_sql.upper()}' AND {use_filter} AND Sale_Price >= 5000"
                r_ct = requests.get(
                    cfg["url"],
                    params={
                        "where": w_ct,
                        "outFields": compact_fields["CT"],
                        "returnGeometry": "true",
                        "maxAllowableOffset": 0.0003,
                        "outSR": "4326",
                        "resultRecordCount": 30,
                        "f": "json",
                    },
                    timeout=10,
                )
                seen_s = {x["apn"] for x in sold_comps}
                for ft in (r_ct.json().get("features") or []):
                    p = _parse_arcgis_feature_for_state("CT", ft)
                    apn = p["parcel"].upper()
                    if not apn or apn == subj_apn or apn in seen_s or p["imp_val"] > 25000:
                        continue
                    if not _is_compatible_comp(p["acres"], p["prop_type"], p["sale_price"], p["actual_val"], sale_date=p["sale_date"]):
                        continue
                    seen_s.add(apn)
                    dist = _haversine_miles(lat, lon, p["lat"], p["lon"])
                    sold_comps.append({
                        "apn": apn,
                        "address": p["situs_address"],
                        "city": p["city"],
                        "acres": p["acres"],
                        "price": p["sale_price"],
                        "price_per_acre": round(p["sale_price"] / p["acres"], 0) if p["acres"] > 0 else 0.0,
                        "sale_date": p["sale_date"] or "Recorded",
                        "county_val": p["actual_val"],
                        "zoning": p["prop_type"],
                        "distance_mi": dist,
                        "comp_type": "CT Same-Town Vacant Deed Sale",
                    })
                if sold_comps:
                    used_mi = max(used_mi, max((x["distance_mi"] for x in sold_comps[:8]), default=used_mi))
            except Exception:
                pass

    sold_comps.sort(key=lambda x: x["distance_mi"])
    assessed_comps.sort(key=lambda x: x["distance_mi"])
    nearby_homes.sort(key=lambda x: -x["total_val"])
    return {
        "sold_comps": sold_comps[:8],
        "assessed_comps": assessed_comps[:8],
        "nearby_homes": nearby_homes[:6],
        "radius_miles": used_mi,
        "source": cfg["name"],
    }


# ==============================================================================
# 4. REGIME-AWARE UNDERWRITING & UNIVERSAL 50-STATE RESOLVER
# ==============================================================================

def build_regime_decision_guidance(state_code: str, county_val: float = 0.0, fema: str = "", wetland: str = "") -> Dict[str, Any]:
    """Generate state-regime-specific decision guidance (Tax Lien vs Tax Deed vs Redeemable Deed vs Hybrid)."""
    st = US_STATES_50.get(state_code.upper())
    if not st:
        return {}
    rm = REGIME_META[st["regime"]]
    bullets = []
    if st["regime"] == "tax_lien":
        bullets.append(f"Yield Play: Earn {st['statutory_rate']} over {st['redemption_period']} redemption window.")
        bullets.append("Target Tax-to-Value Ratio (TVR) < 10% and verify whether high-bid premiums earn 0% interest.")
        if state_code == "FL":
            bullets.append("FL 5% Floor Rule: Even a 0.25% bid earns a guaranteed 5% minimum penalty on redemption!")
        elif state_code == "NJ":
            bullets.append("NJ Subsequent Tax Strategy: Bid 0% + smart premium on Year 1, then pay subsequent quarters at 18%!")
        elif state_code == "IL":
            bullets.append("IL P.A. 103-0555: Max penalty is 9%/6mo (18%/yr); $0 non-refundable premium; subsequent taxes earn 12%/yr.")
    elif st["regime"] == "tax_deed":
        bullets.append(f"Ownership Play: Direct deed acquisition ({st['redemption_period']}). Target Max Auction Bid <= 35%–40% ERV.")
        bullets.append("Budget $2,500–$4,500 for Quiet Title (or Tax Title Services) to unlock retail mortgageable resale.")
        if state_code == "NC":
            bullets.append("NC 10-Day Upset Rule: Expect rolling +5% ($750 min) upset bids; never exceed your ceiling!")
    elif st["regime"] == "redeemable_deed":
        bullets.append(f"Dual Upside: Collect {st['statutory_rate']} if redeemed within {st['redemption_period']}, OR keep full deed equity!")
        bullets.append("CRITICAL RULE: Do NOT spend money on major rehab/repairs during the redemption window!")
        if state_code == "TX":
            bullets.append("TX Dual Redemption: 6 mos (25% flat penalty) on non-homestead/vacant land; 2 yrs (25% Yr1 / 50% Yr2) on homestead/ag!")
        elif state_code == "GA":
            bullets.append("GA Barment Rule: Wait 12 mos, serve statutory Barment notice (45 days), then file Quiet Title.")
    else:  # hybrid
        bullets.append(f"Hybrid Regime ({st['bidding_method']}): Verify whether THIS county's auction is Lien, Upset, Judicial, or OTC!")
        if state_code == "PA":
            bullets.append("PA Trap Warning: UPSET sales leave mortgages intact — bid JUDICIAL or REPOSITORY OTC for free & clear title!")
        elif state_code == "SC":
            bullets.append("SC Q4 Penalty Cap: Months 10–12 cap the 12% penalty to opening delinquent tax amount — avoid big overbids!")

    if not st["disclosure"]:
        bullets.append("NON-DISCLOSURE STATE: Public GIS hides recorded deed prices — verify comps via Zillow/MLS/Broker BPO or REALIE_API_KEY!")

    f_up = str(fema or "").upper()
    if any(z in f_up for z in ("ZONE AE", "ZONE A ", "ZONE VE", "ZONE AO", "ZONE AH")) or f_up.endswith("ZONE A"):
        bullets.append("FLOOD HAZARD: Parcel touches FEMA 100-Yr Floodplain — apply 25%–35% haircut & confirm buildable pad.")
    if wetland and "NONE" not in str(wetland).upper() and "VERIFY" not in str(wetland).upper():
        bullets.append(f"WETLAND ALERT ({wetland}): Verify upland buildable area before bidding.")

    return {
        "state": st["code"],
        "state_name": st["name"],
        "regime": st["regime"],
        "regime_label": rm["label"],
        "regime_emoji": rm["emoji"],
        "disclosure": st["disclosure"],
        "disclosure_label": "Disclosure State (Public Deed Prices)" if st["disclosure"] else "Non-Disclosure State (Private Deed Prices)",
        "statutory_rate": st["statutory_rate"],
        "redemption_period": st["redemption_period"],
        "bidding_method": st["bidding_method"],
        "platforms": st["platforms"],
        "quiet_title": st["quiet_title"],
        "bullets": bullets,
    }


def search_nationwide_property(raw_query: str, state_override: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Universal 50-State / 3,143-County Property & Parcel Resolver:
      1. Detects target U.S. state (explicit override or parsed from query).
      2. For the 7 Free Live Statewide GIS states (NC, WI, NJ, MN, IN, WV, VA):
         - Tries direct APN / street search if query looks like an APN or has state prefix.
         - Geocodes address via U.S. Census Geocoder -> performs exact spatial point-intersect on Statewide GIS!
      3. For ALL OTHER 39 states + DC (TX, FL, GA, CA, OH, PA, TN, SC, AL, etc.):
         - Geocodes any address via U.S. Census Geocoder (exact County, State, FIPS, Lat/Lon).
         - Optionally enriches via Realie.ai if REALIE_API_KEY is configured.
      4. Enriches EVERY parcel nationwide with live FEMA NFHL Flood Zone, USFWS NWI Wetlands,
         optional Census ACS County Median Value, and State-Regime Decision Playbook!
    """
    q = str(raw_query or "").strip()
    if not q or len(q) < 3:
        return []

    # 0. Decode Land Portal URLs automatically (e.g. https://landportal.com/?property=<base64>)
    lp_info = parse_landportal_url(q)
    lp_extra_addr = ""
    if lp_info:
        if lp_info.get("state") and not state_override:
            state_override = lp_info["state"]
        lp_extra_addr = lp_info.get("extra_text") or ""
        if lp_info.get("resolved_query"):
            q = lp_info["resolved_query"]

    st_code = normalize_state_code(state_override) if state_override else detect_us_state_from_query(q)
    cleaned_token = q
    if st_code:
        # Strip leading state code if user wrote "NC 1703498211" or "TX 1600 Congress Ave..."
        cleaned_token = re.sub(rf"^{st_code}\b[\s,:-]*", "", q, flags=re.I).strip() or q
        # Also strip trailing state code for APN-like queries (e.g. "09-204-037 NC" or "09204037 NC")
        if re.match(rf"^[A-Z0-9\-\._/:]+\s*,?\s*{st_code}$", cleaned_token, re.I) and sum(c.isdigit() for c in cleaned_token) >= 4:
            cleaned_token = re.sub(rf"[\s,]+{st_code}$", "", cleaned_token, flags=re.I).strip() or cleaned_token

    rec: Optional[Dict[str, Any]] = None
    geo: Optional[Dict[str, Any]] = None

    # A0. Connecticut SmartMLS / CAMA Map-Block-Lot fast path (e.g. "EWIN M:112 B:16 L:11", "NBRI M:C6D B:198")
    ct_mbl = parse_ct_mbl_query(q if st_code != "CT" else f"CT {cleaned_token}")
    if ct_mbl:
        st_code = "CT"
        rec = query_ct_cama_mbl(ct_mbl)
        # If town uses alternate CAMA IDs (like Suffield/Bloomfield/Granby) and user passed a street address after the URL, use it;
        # otherwise short-circuit immediately instead of sending raw "SUFF M:00012..." to Census/Nominatim!
        if not rec:
            if lp_extra_addr:
                q = lp_extra_addr
                cleaned_token = lp_extra_addr
            else:
                return []

    # A0b. Connecticut exact SQL street-address lookup BEFORE Census geocoder (prevents 50 Erwin Pl -> 42 Erwin Pl drift!)
    if not rec and st_code == "CT" and re.search(r"\b\d{1,6}\s+[A-Za-z]{3,}", cleaned_token):
        rec = _query_ct_cama_street_sql(cleaned_token)

    # A. If query looks like a pure APN/PIN (digits with optional - / _ . spaces, no street words) and state has live GIS -> direct attribute lookup first!
    has_apn_sep = any(ch in cleaned_token for ch in ("-", "_", ".", "/"))
    digit_count = sum(c.isdigit() for c in cleaned_token)
    looks_like_apn = bool(
        re.match(r"^[A-Z0-9\-\.\s/:_]{4,35}$", cleaned_token, re.I)
        and digit_count >= (4 if has_apn_sep else 5)
        and not re.match(r"^\d+\s+[A-Z]{3,}", cleaned_token, re.I)
        and not re.search(r"\b(st|street|ave|rd|road|dr|drive|ln|lane|blvd|ct|way|pl|cir|hwy)\b", cleaned_token, re.I)
    )
    if not rec and st_code in STATEWIDE_GIS_ENDPOINTS and looks_like_apn:
        rec = query_statewide_gis_by_apn_or_text(st_code, cleaned_token)
        if not rec and lp_extra_addr:
            q = lp_extra_addr
            cleaned_token = lp_extra_addr

    # B. Geocode via Universal 3,143-County U.S. Census Geocoder (+ Nominatim fallback)
    if not rec:
        geo_query = q
        if st_code and not re.search(rf"\b{st_code}\b|\b{re.escape(US_STATES_50[st_code]['name'])}\b", q, re.I):
            geo_query = f"{cleaned_token}, {st_code}"
        geo = geocode_us_address_live(geo_query)
        if geo:
            # Guard: if Land Portal FIPS or explicit override locked the state (e.g. CT), never accept a cross-state geocoder hit (like "Suffield Ct, Charlotte NC")!
            if lp_info and lp_info.get("state") and geo.get("state") and geo["state"].upper() != lp_info["state"].upper():
                geo = None
        if geo:
            st_code = geo.get("state") or st_code
            if st_code in STATEWIDE_GIS_ENDPOINTS:
                rec = query_statewide_gis_by_point(st_code, geo["lat"], geo["lon"], geo_fallback=geo)

    # C. If still no hit in live statewide GIS, try street text query on statewide GIS
    if not rec and st_code in STATEWIDE_GIS_ENDPOINTS:
        first_part = cleaned_token.split(",")[0].strip()
        if len(first_part) >= 5:
            rec = query_statewide_gis_by_apn_or_text(st_code, first_part)

    # D. Build base nationwide record from Census Geocoder if state has no free statewide GIS (e.g. TX, FL, GA, CA, OH, PA, TN...)
    if not rec and geo and st_code and st_code in US_STATES_50:
        rec = {
            "state": st_code,
            "county": geo.get("county") or "County",
            "parcel": "See County CAD/Assessor",
            "state_parcel_id": "",
            "situs_address": geo.get("street") or geo.get("matched_address") or cleaned_token,
            "city": geo.get("city") or "",
            "zip": geo.get("zip") or "",
            "owner": "See County Assessor / Enable REALIE_API_KEY",
            "mailing_address": "See County Assessor",
            "is_absentee": False,
            "land_val": 0.0,
            "imp_val": 0.0,
            "actual_val": 0.0,
            "assessed_val": 0.0,
            "total_billed": 0.0,
            "acres": 0.0,
            "dims_ft": "See County Plat",
            "min_side_ft": 999.0,
            "prop_type": "Real Property",
            "year_built": "",
            "sale_price": 0.0,
            "sale_date": "",
            "subdivision": "",
            "legal": "Verify on County Assessor / CAD",
            "lat": geo.get("lat") or 0.0,
            "lon": geo.get("lon") or 0.0,
            "data_source": geo.get("source") or "U.S. Census Nationwide Geocoder (3,143 Counties)",
        }

    if not rec or not rec.get("state") or rec["state"] not in US_STATES_50:
        return []

    st_code = rec["state"]
    st_meta = US_STATES_50[st_code]

    # E. Optional Realie.ai Nationwide Parcel Enrichment (if REALIE_API_KEY is set and attributes are missing)
    if (rec["actual_val"] <= 0 or "See County" in rec["owner"]) and rec.get("situs_address"):
        realie = fetch_realie_property_optional(rec["situs_address"], st_code, rec.get("city", ""), rec.get("zip", ""))
        if realie:
            for k, v in realie.items():
                if v not in (None, "", 0, 0.0):
                    rec[k] = v

    # F. Live FEMA NFHL Flood + USFWS NWI Wetlands + Optional Census ACS County Stats
    rec["fema"] = fetch_fema_flood_live(rec["lat"], rec["lon"])
    rec["wetland"] = fetch_nwi_wetland_live(rec["lat"], rec["lon"])
    if geo and geo.get("state_fips") and geo.get("county_fips"):
        acs = fetch_census_acs_county_optional(geo["state_fips"], geo["county_fips"])
        if acs:
            rec["county_acs"] = acs

    # G. Attach Regime-Aware Statutory Playbook & Links
    guidance = build_regime_decision_guidance(st_code, rec["actual_val"], rec["fema"], rec["wetland"])
    rec["regime"] = st_meta["regime"]
    rec["regime_label"] = REGIME_META[st_meta["regime"]]["label"]
    rec["regime_guidance"] = guidance
    rec["disclosure"] = st_meta["disclosure"]
    rec["statutory_rate"] = st_meta["statutory_rate"]
    rec["redemption_period"] = st_meta["redemption_period"]

    # Grade summary
    risk_flags = []
    f_up = rec["fema"].upper()
    if any(z in f_up for z in ("ZONE AE", "ZONE A ", "ZONE VE", "ZONE AO")) or f_up.endswith("ZONE A"):
        risk_flags.append(f"FEMA Flood ({rec['fema']})")
    if rec["wetland"] and "NONE" not in rec["wetland"].upper() and "VERIFY" not in rec["wetland"].upper():
        risk_flags.append(f"Wetland ({rec['wetland']})")
    if not st_meta["disclosure"]:
        risk_flags.append("Non-Disclosure State (Verify MLS/Zillow Comps)")
    rec["risk_flags"] = risk_flags

    if risk_flags and any("Flood" in f or "Wetland" in f for f in risk_flags):
        rec["grade"] = "Grade C (Flood/Wetland Risk)"
        rec["bid_decision"] = "Apply 25%–40% Risk Haircut"
    elif rec["actual_val"] > 0:
        rec["grade"] = f"Live GIS Verified ({REGIME_META[st_meta['regime']]['short']})"
        rec["bid_decision"] = f"Run /comp for {REGIME_META[st_meta['regime']]['short']} Offer & Max Bid"
    else:
        rec["grade"] = f"Geocoded ({REGIME_META[st_meta['regime']]['short']})"
        rec["bid_decision"] = "Verify County CAD Value & Run /comp"

    rec["why_pick"] = guidance["bullets"][0] if guidance.get("bullets") else st_meta["key_notes"]

    # Useful links
    q_cad = urllib.parse.quote(f"{rec['county']} County {st_meta['name']} property assessor tax search")
    q_tax = urllib.parse.quote(f"{rec['county']} County {st_meta['name']} delinquent tax sale")
    rec["assessor_link"] = f"https://www.google.com/search?q={q_cad}"
    rec["treasurer_link"] = f"https://www.google.com/search?q={q_tax}"
    rec["google_maps_url"] = f"https://www.google.com/maps?q={rec['lat']},{rec['lon']}" if (rec["lat"] and rec["lon"]) else ""
    rec["sos_url"] = st_meta["sos_url"]

    return [rec]


# ==============================================================================
# 5. TELEGRAM HTML FORMATTERS (4 REGIMES, 50-STATE PLAYBOOKS & DOSSIERS)
# ==============================================================================

def get_states_by_regime(regime_key: str) -> List[Dict[str, Any]]:
    return sorted(
        [m for m in US_STATES_50.values() if m["regime"] == regime_key],
        key=lambda x: x["name"],
    )


def format_all_50_states_overview_html() -> str:
    esc = html.escape
    liens = get_states_by_regime("tax_lien")
    deeds = get_states_by_regime("tax_deed")
    redeem = get_states_by_regime("redeemable_deed")
    hybrid = get_states_by_regime("hybrid")
    total_counties = sum(m["counties"] for m in US_STATES_50.values())
    live_gis_states = sorted([m["code"] for m in US_STATES_50.values() if m["gis_tier"] in ("live_specialized", "live_statewide_gis")])
    live_gis_counties = sum(US_STATES_50[c]["counties"] for c in live_gis_states)
    nondisc = sorted([m["code"] for m in US_STATES_50.values() if not m["disclosure"]])

    lines = [
        "🇺🇸 <b>50-STATE / 3,143-COUNTY TAX SALE INTELLIGENCE HUB</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"🗺️ <b>Coverage:</b> <b>50 States + DC ({total_counties:,} Counties)</b>",
        f"⚡ <b>FREE Live Parcel GIS APIs ({len(live_gis_states)} States / ~{live_gis_counties} Counties):</b> <code>{', '.join(live_gis_states)}</code>",
        "🛰️ <b>All 3,143 Counties Live:</b> U.S. Census Geocoder + FEMA Flood + USFWS Wetlands + Skip-Trace + Zillow/Redfin Links",
        "",
        "📚 <b>BROWSE BY STATUTORY TAX SALE REGIME:</b>",
        f"• 🟢 <code>/liens</code> — <b>Tax Lien States ({len(liens)})</b>: <code>{', '.join(x['code'] for x in liens)}</code>",
        f"• 🔵 <code>/deeds</code> — <b>Pure Tax Deed States ({len(deeds)})</b>: <code>{', '.join(x['code'] for x in deeds)}</code>",
        f"• 🟣 <code>/redeemable</code> — <b>Redeemable Deed States ({len(redeem)})</b>: <code>{', '.join(x['code'] for x in redeem)}</code>",
        f"• 🟡 <code>/hybrid</code> — <b>Hybrid States ({len(hybrid)})</b>: <code>{', '.join(x['code'] for x in hybrid)}</code>",
        "",
        f"🔒 <b>Non-Disclosure States ({len(nondisc)}):</b> <code>{', '.join(nondisc)}</code> <i>(deed prices private — verify comps via MLS/Zillow)</i>",
        "",
        "💡 <b>HOW TO USE NATIONWIDE COMMANDS:</b>",
        "• <code>/state TX</code> or <code>/state FL</code> or <code>/state NC</code> — Full State Tax Sale Playbook",
        "• <code>/comp 1600 Congress Ave, Austin, TX 78701</code> — Nationwide Comp &amp; Regime Report",
        "• <code>/comp 222 W Hargett St, Raleigh, NC 27601</code> — Live NC OneMap GIS + Comps + Contact",
        "• <code>/comp 2 E Main St, Madison, WI 53703</code> — Live WI Statewide GIS + Comps",
        "• <code>/comp 125 W State St, Trenton, NJ 08608</code> — Live NJGIN Recorded Deed Sales!",
        "• <code>/contact &lt;Any U.S. Address or APN&gt;</code> — Owner Contact &amp; Skip-Trace",
    ]
    return "\n".join(lines)


def format_states_by_regime_html(regime_key: str) -> str:
    esc = html.escape
    rm = REGIME_META[regime_key]
    states = get_states_by_regime(regime_key)
    tot_c = sum(s["counties"] for s in states)

    lines = [
        f"{rm['emoji']} <b>{esc(rm['label'].upper())} ({len(states)} Jurisdictions | {tot_c:,} Counties)</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"<i>{esc(rm['tagline'])}</i>",
        "",
    ]
    for s in states:
        gis_badge = "⚡LIVE GIS" if s["gis_tier"] in ("live_specialized", "live_statewide_gis") else "🛰️Geo+FEMA"
        disc_badge = "" if s["disclosure"] else " 🔒Non-Disc"
        lines.append(
            f"• <b>{esc(s['name'])} (<code>{s['code']}</code>)</b> [{s['counties']} co | {gis_badge}{disc_badge}]\n"
            f"  💰 {esc(s['statutory_rate'])} | ⏳ {esc(s['redemption_period'])}"
        )

    lines.extend([
        "",
        "💡 <i>Send</i> <code>/state &lt;ST&gt;</code> <i>(e.g.</i> <code>/state TX</code><i>,</i> <code>/state NC</code><i>,</i> <code>/state FL</code><i>) for full rules, platforms &amp; live lookups!</i>",
        "🔀 <i>Switch Regimes:</i> <code>/liens</code> | <code>/deeds</code> | <code>/redeemable</code> | <code>/hybrid</code> | <code>/states</code>",
    ])
    return "\n".join(lines)


def format_state_card_html(state_code: str) -> str:
    esc = html.escape
    st = US_STATES_50.get(state_code.upper())
    if not st:
        return "❌ Unknown U.S. state. Try <code>/state TX</code>, <code>/state FL</code>, <code>/state NC</code>, or <code>/states</code>."

    rm = REGIME_META[st["regime"]]
    gis_ep = STATEWIDE_GIS_ENDPOINTS.get(st["code"]) or {}
    gis_map = {
        "live_specialized": "⚡ Deep Specialized Live Engine + County GIS + Trap Detector",
        "live_statewide_gis": f"⚡ FREE Live Statewide Parcel GIS API ({gis_ep.get('name', 'Statewide GIS')})",
        "nationwide_geocoder": "🛰️ Live Census Geocoder (All Counties) + FEMA Flood + NWI Wetlands + Realie API Hook",
    }
    disc_txt = "🔓 Disclosure State (Public Recorded Sale Prices)" if st["disclosure"] else "🔒 NON-DISCLOSURE State (Deed Prices Private — Verify MLS/Zillow!)"

    lines = [
        f"{rm['emoji']} <b>{esc(st['name'].upper())} ({st['code']}) — {esc(rm['short'].upper())} PLAYBOOK</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"🏛️ <b>Counties / Jurisdictions:</b> <b>{st['counties']}</b>",
        f"⚖️ <b>Statutory Regime:</b> <b>{esc(rm['label'])}</b> (<code>{rm['command']}</code>)",
        f"📊 <b>Price Disclosure:</b> {disc_txt}",
        f"📡 <b>Live Bot Data Feed:</b> {esc(gis_map[st['gis_tier']])}",
        "",
        "📜 <b>STATUTORY TAX SALE RULES:</b>",
        f"• 💰 <b>Interest / Penalty:</b> <b>{esc(st['statutory_rate'])}</b>",
        f"• ⏳ <b>Redemption Period:</b> <b>{esc(st['redemption_period'])}</b>",
        f"• 🔨 <b>Bidding Method:</b> {esc(st['bidding_method'])}",
        f"• 🌐 <b>Auction Platforms:</b> {esc(st['platforms'])}",
        f"• 🛡️ <b>Title Clearance:</b> <i>{esc(st['quiet_title'])}</i>",
        "",
        f"🧠 <b>INVESTOR STRATEGY NOTES:</b>\n<i>{esc(st['key_notes'])}</i>",
        "",
        f"🔗 <a href=\"{esc(st['sos_url'])}\">{esc(st['name'])} Secretary of State LLC Lookup</a>",
        f"💡 <i>Query any {st['code']} property live:</i> <code>/comp &lt;Street Address, City, {st['code']}&gt;</code>",
    ]
    return "\n".join(lines)


def format_nationwide_dossier_html(d: Dict[str, Any]) -> str:
    """Render a crisp Telegram HTML Dossier for any parcel resolved by nationwide_engine."""
    esc = html.escape
    st = str(d.get("state") or "US").upper()
    st_meta = US_STATES_50.get(st, {})
    rm = REGIME_META.get(st_meta.get("regime", "tax_deed"), REGIME_META["tax_deed"])

    county = str(d.get("county") or "County").upper()
    apn = str(d.get("parcel") or "N/A")
    situs = str(d.get("situs_address") or "See County Assessor")
    city = str(d.get("city") or "")
    zcode = str(d.get("zip") or "")
    full_addr = ", ".join(p for p in [situs, city, f"{st} {zcode}".strip()] if p)
    owner = str(d.get("owner") or "See County Assessor")
    mailing = str(d.get("mailing_address") or "See County Assessor")
    act = float(d.get("actual_val") or 0.0)
    lnd = float(d.get("land_val") or 0.0)
    imp = float(d.get("imp_val") or 0.0)
    billed = float(d.get("total_billed") or 0.0)
    sp = float(d.get("sale_price") or 0.0)
    sd = str(d.get("sale_date") or "")
    ac = float(d.get("acres") or 0.0)
    fema = str(d.get("fema") or "Verify")
    wet = str(d.get("wetland") or "None")
    guidance = d.get("regime_guidance") or build_regime_decision_guidance(st, act, fema, wet)

    lines = [
        f"{rm['emoji']} <b>{esc(county)} COUNTY, {esc(st)} — {esc(rm['short'].upper())} DOSSIER</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 <b>Location:</b> <code>{esc(full_addr)}</code>",
        f"🏷️ <b>APN / Parcel ID:</b> <code>{esc(apn)}</code> | <b>Size:</b> <b>{ac:.3f} ac</b> ({esc(str(d.get('dims_ft') or 'See Plat'))})",
        f"📡 <b>Live Source:</b> <i>{esc(str(d.get('data_source') or 'Nationwide GIS'))}</i>",
        f"🛰️ <b>FEMA Flood:</b> <code>{esc(fema)}</code> | <b>Wetland:</b> <code>{esc(wet)}</code>",
        f"👤 <b>Owner:</b> <code>{esc(owner)}</code>" + (" <i>(Absentee!)</i>" if d.get("is_absentee") else ""),
    ]
    if mailing and mailing != "See County Assessor":
        lines.append(f"📬 <b>Mailing:</b> <code>{esc(mailing)}</code>")

    lines.append("")
    lines.append("💰 <b>VALUATION &amp; TAX METRICS:</b>")
    if act > 0:
        lines.append(f"• <b>Est. Value:</b> <b>${act:,.0f}</b> (Land ${lnd:,.0f} | Imp ${imp:,.0f})")
    else:
        lines.append("• <b>Est. Value:</b> <i>Check County CAD/Assessor link below (or set REALIE_API_KEY)</i>")
    if billed > 0:
        lines.append(f"• <b>Annual Tax Billed:</b> <b>${billed:,.2f}</b>")
    if sp > 0:
        lines.append(f"• <b>Last Recorded Sale:</b> <b>${sp:,.0f}</b> ({esc(sd or 'Recorded')})")

    lines.extend([
        "",
        f"⚖️ <b>{esc(st_meta.get('name', st).upper())} STATUTORY PLAYBOOK ({esc(rm['short'])}):</b>",
        f"• <b>Rate / Penalty:</b> <b>{esc(st_meta.get('statutory_rate', 'N/A'))}</b> | <b>Redemption:</b> <b>{esc(st_meta.get('redemption_period', 'N/A'))}</b>",
        f"• <b>Disclosure:</b> {esc(guidance.get('disclosure_label', ''))}",
    ])
    for b in (guidance.get("bullets") or [])[:3]:
        lines.append(f"• <i>{esc(b)}</i>")

    links_row = []
    if d.get("google_maps_url"):
        links_row.append(f"<a href=\"{esc(d['google_maps_url'])}\">Google Maps</a>")
    if d.get("assessor_link"):
        links_row.append(f"<a href=\"{esc(d['assessor_link'])}\">County Assessor</a>")
    if d.get("sos_url"):
        links_row.append(f"<a href=\"{esc(d['sos_url'])}\">{st} SOS LLC</a>")
    if links_row:
        lines.append("")
        lines.append("🔗 " + " | ".join(links_row))

    q_hint = full_addr if apn in ("N/A", "See County CAD/Assessor") else f"{st} {apn}"
    try:
        from title_search_engine import analyze_nationwide_title, format_compact_checklist_telegram_html
        ts_res = analyze_nationwide_title(d)
        lines.append("")
        lines.append(format_compact_checklist_telegram_html(ts_res, q_hint=q_hint))
    except Exception:
        pass

    lines.append(f"💡 <i>Next:</i> <code>/comp {esc(q_hint)}</code> | <code>/title {esc(q_hint)}</code> | <code>/contact {esc(q_hint)}</code> | <code>/state {st}</code>")
    return "\n".join(lines)
