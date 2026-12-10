---
category: synthesis
tags: [bot-user-manual, telegram-bot, 50-states, tax-liens, tax-deeds, redeemable-deeds, comp-reports, skip-trace, quick-reference]
created: 2026-12-03
updated: 2026-12-03
sources:
  - "[real_estate_telegram_bot.py](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/real_estate_telegram_bot.py)"
  - "[nationwide_engine.py](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/nationwide_engine.py)"
  - "[comp_report_engine.py](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/comp_report_engine.py)"
  - "[skip_trace_engine.py](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/skip_trace_engine.py)"
  - "[app.py](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/app.py)"
  - "[50-State Statutory Tax Sale Matrix](file:///c:/Obsedian/RealEstateResearch/RealEstateResearch/wiki/synthesis/50-State%20Statutory%20Tax%20Sale%20Matrix.md)"
---

# BOT USER MANUAL — 50-State Real Estate & Tax Sale Intelligence Bot

A complete, copy-paste desk reference for operating the **50-State / 3,143-County Real Estate & Tax Sale Telegram Bot** and the companion **Live Render Web Platform** (`https://maryland-tax-lien-otc-platform.onrender.com`).

> [!TIP]
> **Direct Lookup Shortcut:** You do **not** always need a slash command. Sending any **U.S. street address**, **Arkansas APN** (`930-22597-000`), **Illinois PIN** (`33-31-402-022-0000`), **Colorado Account** (`R017432`), or **Maryland SDAT ID** (`2208008388`) directly in chat automatically routes to the right state and county engine.

---

## 1. 🇺🇸 50-State Tax Sale Regime Commands (All 3,143 Counties)

Browse all **50 U.S. states + DC** categorized into the **4 statutory tax sale regimes**, complete with interest/penalty rates, redemption periods, bidding methods, auction platforms, and **Disclosure (`39`) vs. Non-Disclosure (`12`)** alerts.

| Command | Aliases | What It Shows |
| :--- | :--- | :--- |
| `/states` | `/50states`, `/usa`, `/us` | **50-State / 3,143-County Master Hub** — shows all 4 regime counts, the **`11` Free Live Parcel GIS states (`825` counties)**, and the **`12` Non-Disclosure states**. |
| `/liens` | `/taxliens`, `/taxlien` | **🟢 Tax Lien States (`15 + DC`):** `AZ, CO, DC, FL, IA, IL, IN, KY, MD, MS, MT, NE, NJ, SD, WV, WY` — statutory yield (`6%–24%/yr`), redemption windows, FL 5% floor, IL `P.A. 103-0555` (`9%/6mo = 18%/yr`), NJ subsequent-tax strategy. |
| `/deeds` | `/taxdeeds`, `/taxdeed` | **🔵 Pure Tax Deed States (`18`):** `AK, AR, CA, ID, KS, ME, MI, MN, NC, ND, NH, NM, NV, OR, UT, VA, WA, WI` — direct ownership auctions, AR 0-day post-sale, NC 10-day rolling upset bids, Quiet Title rules. |
| `/redeemable` | `/redeem` | **🟣 Redeemable Tax Deed States (`8`):** `CT, DE, GA, HI, RI, TN, TX, VT` — huge flat penalties (`TX 25%/50%`, `GA 20%`, `DE 15%–20%`, `TN 12%`) + mandatory **DO NOT REHAB during redemption** guardrails. |
| `/hybrid` | — | **🟡 Hybrid / Dual-System States (`9`):** `AL, LA, MA, MO, NY, OH, OK, PA, SC` — county- and round-specific warnings (PA Upset vs. Judicial vs. Repository, SC Q4 penalty cap, MO 1st/2nd vs. 3rd/OTC). |

---

## 2. 📜 State Playbooks & Direct 2-Letter State Lookups

Pull any state's full statutory rulebook OR query a specific property inside that state immediately:

| Command Pattern | Copy-Paste Examples | Result |
| :--- | :--- | :--- |
| `/state <ST>` | `/state TX`, `/state FL`, `/state NC`, `/state NJ`, `/state PA`, `/state North Carolina` | Full **State Statutory Playbook**: county count, regime, Disclosure vs. Non-Disclosure flag, interest/penalty rate, redemption window, bidding method, primary auction platforms, Quiet Title note, and State SOS LLC lookup link. |
| `/<st>` *(2-letter shortcut)* | `/tx`, `/fl`, `/ga`, `/nc`, `/nj`, `/wi`, `/mn`, `/va`, `/wv`, `/in`, `/oh`, `/pa`, `/tn`, `/sc`, `/ca`, `/az`, `/nv` | Instant State Playbook card for any of the 50 states + DC (note: `/ar` and `/il` open their dedicated deep county hubs below). |
| `/<st> <Address or APN>` | `/nc 100 Fayetteville St, Raleigh`, `/nj 125 W State St, Trenton`, `/tx 1600 Congress Ave, Austin`, `/wi 210 Martin Luther King Jr Blvd, Madison` | Runs live Statewide Parcel GIS (when available) + U.S. Census Geocoder + live FEMA NFHL Flood + USFWS NWI Wetlands + state-regime underwriting dossier. |
| `/state <ST> <Address or APN>` | `/state TX 1600 Congress Ave, Austin, TX 78701` | Same live property dossier via explicit `/state` syntax. |

---

## 3. 📊 Nationwide Comp Reports, Offer Matrix & Shareable Buyer/Seller Links

Generate instant **Comparable Sales & Offer Reports** across **all 50 states** with automatic FEMA flood, USFWS wetland, physical risk haircuts, Seller Opening Offer & MAO, Tax Auction Max Bid Ceiling, Buyer Wholesale/Retail/CFD pricing, State Tax Sale Regime guidance, and **3 shareable web report links**:

### Copy-Paste Live Comp & Land Portal Examples
* **Land Portal Comp-First Analyzer (`/lp` — `$0` Paid API Spend, Comp First → Offer Bands → Free Lead Prep):**
  * `/lp https://landportal.com/?property=...` *(or just paste any bare `landportal.com/?property=...` URL directly in chat — auto-routes to `/lp`!)*
  * `/lp https://landportal.com/?property=... 50 Erwin Pl New Britain CT` *(optional street address fallback for alternate-CAMA towns like Suffield CT)*
  * `/lp NBRI M:C6D B:198` | Render Web API: `GET /api/lp?url=<landportal_url>`
* **Connecticut (Live `2026 CT GIS CAMA` — `169` Towns + REAL Recorded Deed Sales + 2-Part & 3-Part SmartMLS `M:B:L` Codes!):**
  * `/comp EWIN M:112 B:16 L:11` | `/contact EWIN M:112 B:16 L:11` *(3-part `M:B:L`)*
  * `/comp NBRI M:C6D B:198` | `/contact NBRI M:C6D B:198` *(2-part `M:B` New Britain format)*
  * `/contact 50 Erwin Pl New Britain CT` *(exact SQL CT house-number matching — zero geocoder drift!)*
  * `/comp East Windsor M:112 B:16 L:11` | `/comp 210 Capitol Ave, Hartford, CT 06106`
* **North Carolina (Live `NC OneMap` — `100` Counties + Radius Comps):**
  * `/comp 100 Fayetteville St, Raleigh, NC 27601`
* **New Jersey (Live `NJGIN` — `21` Counties + REAL Recorded Deed Sales!):**
  * `/comp 125 W State St, Trenton, NJ 08608`
* **Minnesota (Live `MnGeo PRISM` — `87` Counties + EMV Comps):**
  * `/comp 218 Ferndale St N, Maplewood, MN 55119`
* **Wisconsin (Live `WI Statewide Parcels DB` — `72` Counties + Comps):**
  * `/comp 210 Martin Luther King Jr Blvd, Madison, WI 53703`
* **Texas (Live Census Geocoder + `25%/50%` Redeemable Deed Rules + Non-Disclosure Alert + FEMA/NWI):**
  * `/comp 1600 Congress Ave, Austin, TX 78701`
* **Maryland (Live `MD iMAP` — `24` Jurisdictions + REAL Recorded Deed Sales!):**
  * `/comp 3809 Chestnut Grove Rd, Keedysville MD`
  * `/comp 2208008388`
* **Arkansas (Live `AR GIS` — `75` Counties + POA/SID/Sliver Trap Detector):**
  * `/comp 930-22597-000`
  * `/comp 888-00040-000`
  * `/comp 4400-08110-0000`
* **Save Comp Report Directly to Obsidian Wiki:**
  * `/comp save <Address or APN>` *(alias `/comps`)*

### Understanding the 3 Shareable Web Links Generated by `/comp`
Every `/comp` card returns 3 live web URLs hosted on Render:
1. **📊 Investor Deal Desk (`&view=investor`, default):** Full internal numbers — Seller Opening Offer, Seller MAO, Auction Max Bid, Buyer Wholesale Spread, State Tax Sale Regime Playbook, **Pre-Purchase 5-Point Lot Checklist & Tier-1 Title Screen**, Owner Skip-Trace Phone/Email/SOS links, and 1-click Copy Link / Print PDF buttons. **Never send this link to buyers or sellers.**
2. **🤝 Shareable Buyer Link (`&view=buyer`):** Clean `Landsswap LLC` Buyer Disposition Brief showing parcel facts, FEMA/NWI clearance, comps, wholesale cash price, and owner-finance CFD terms. **Strictly hides** Seller MAO, internal profit spread, owner phone/email/skip-trace, tax-sale arbitrage rules, **and internal Title/Checklist card**.
3. **📩 Shareable Seller Link (`&view=seller`):** Clean `Landsswap LLC` Cash Purchase Offer & Market Valuation Brief showing retail range, as-is cash offer range, `$0` commissions/closing fees, and comps. **Strictly hides** wholesale resale pricing, profit spread, internal skip-trace data, **and internal Title/Checklist card**.

---

## 4. 📞 Owner Contact, Entity Research & Skip-Trace Commands

Pull owner contact intelligence for **any parcel in any state** so you can call, text, or mail an offer immediately:

| Command | Aliases | Usage & Output |
| :--- | :--- | :--- |
| `/contact <Address or APN>` | `/skip`, `/skiptrace`, `/owner` | Pulls **Owner of Record**, **Mailing Address**, **Absentee Owner flag**, **LLC / Entity detection**, **State SOS Business Registry + OpenCorporates links**, **1-click TruePeopleSearch / FastPeopleSearch / Whitepages + Reverse Mailing-Address links**, a **ready-to-copy SMS offer script** (`Landsswap LLC`), AND **live phone numbers + emails** automatically when `TRACERFY_API_KEY` is configured in Render (`\$0.02–\$0.04/hit`, cached locally so repeat queries cost `\$0`). |

* **Examples:**
  * `/contact 2208008388` *(Maryland SDAT Account)*
  * `/contact 930-22597-000` *(Pine Bluff, AR)*
  * `/contact 100 Fayetteville St, Raleigh, NC 27601` *(North Carolina)*
  * `/contact 1600 Congress Ave, Austin, TX 78701` *(Texas)*

### 4B. ☑️ Deed Protection Guide, 5-Point Pre-Buy Checklist & 50-State Tier-1 Title Screen *(New)*
Built directly from [[Deed Types and Pre-Purchase Lot Checklist]] — free **Tier-1 preliminary public-record screening** *(does NOT replace a licensed title search or Owner's Title Insurance; Tier-2 paid lien APIs kept optional/aside for now)*:

| Command | Aliases | Usage & Output |
| :--- | :--- | :--- |
| `/deed [type]` | `/deedguide`, `/deedtypes` | Complete **5-Deed Protection Spectrum** (`General Warranty` → `Special/Limited Warranty` → `Bargain & Sale` → `Quitclaim` → `Tax/Trustee/Foreclosure`), selection decision tree, and 5-point checklist. Add a deed keyword (e.g., `/deed quitclaim`, `/deed tax`, `/deed special`) for a deep-dive risk card. *(Note: `/deeds` remains the 18 Pure Tax Deed states list!)* |
| `/checklist [Address or APN]` | `/check`, `/prebuy`, `/gate` | Alone: prints blank 5-point checklist guide. With any U.S. address/APN: runs an **auto-filled 5-point Pre-Purchase Lot Checklist** + Tier-1 Title Score (`0–100`, Grade `A–F`). |
| `/title <Address or APN> [deed:<type>]` | `/titlesearch`, `/chain` | **50-State Tier-1 Preliminary Title Screen** — checks Book/Page (Liber/Folio), prior deed chain, Non-Disclosure-aware sale price, owner entity (`LLC / Trust / Estate / Municipal`), narrow sliver (`<45 ft`), FEMA flood & NWI wetlands, value-based search tier (`Sub-$5k` vs `O&E $75–$175` vs `Full 30–60 yr Title Co.`), auto-filled 5-point checklist, and 1-tap links to State Land Records, County Recorder, Tax Collector, Courts, Code Liens, PACER & NETR Online. *Maryland keeps its deep SDAT Liber/Folio audit + appends the 5-point gate!* |

* **Copy-Paste Examples:**
  * `/deed` | `/deed quitclaim` | `/deed tax`
  * `/checklist EWIN M:112 B:16 L:11` *(Connecticut SmartMLS `M:B:L`)*
  * `/title 930-22597-000 deed:quitclaim` *(Arkansas + simulate Quitclaim risk tier)*
  * `/title 145 Forest Rd, Glen Burnie, MD` *(Deep Maryland Liber/Folio + 5-point checklist)*
  * `/title 125 W State St, Trenton, NJ 08608` *(New Jersey NJGIN)*
  * `/title 1600 Congress Ave, Austin, TX 78701 deed:tax` *(Texas Non-Disclosure aware)*
* **Auto-Attached to Investor Cards:** A compact auto-filled 5-point checklist is automatically appended to `/comp`, `/lookup`, `/ar`, `/state <ST> <addr>`, and `/parcel` investor cards, and rendered as a dedicated card on `/comp?q=...` *(strictly hidden on `&view=buyer` and `&view=seller`!)*.

---

## 5. 💎 Deep State & County Engines (AR, IL, CO, IN, MD)

### Arkansas (`75` Counties — Live Statewide GIS + Auto Trap Detector)
* `/ar` or `/arkansas` — Overview of all 75 Arkansas counties, COSL 0-day post-sale rules, and trap checklist.
* `/ar <County or APN>` — Live lookup (e.g., `/ar 930-22597-000`, `/ar Sharp`).
* **Direct County Shortcuts:** `/sharp`, `/vanburen`, `/jefferson`, `/phillips`, `/mississippi`, `/benton`, `/garland`, `/cleburne`, `/izard`, `/craighead`, `/faulkner`, `/baxter`, etc. (e.g., `/sharp 888-00040-000`, `/vanburen 4400-08110-0000`, `/phillips 703-03891-000`).

### Illinois (`31` Priority Counties — `22` Live APIs + `9` Portals)
* `/il` or `/illinois` — Directory of all 31 Illinois priority counties (`P.A. 103-0555` `9%/6mo = 18%/yr` rules + `ILTaxSale` Trustee OTC).
* **Direct County Shortcuts:** `/cook`, `/dupage`, `/lake`, `/kane`, `/will`, `/mchenry`, `/kendall`, `/peoria`, `/tazewell`, `/stclair`, `/madison`, `/mclean`, `/rockisland`, etc. (e.g., `/cook 33-31-402-022-0000`, `/dupage 06-15-117-021`, `/peoria 17-26-329-017`).

### Colorado & Indiana Tax Sale Databases
* `/counties` — Master overview of all indexed county spreadsheets and live multi-state engines.
* `/conejos [query]` — Conejos County, CO 2026 Tax Lien parcels & live TylerHost lookup (e.g., `/conejos R017432`).
* `/gilpin [query]` — Gilpin County, CO 2026 Tax Lien parcels & live InfoEnvoy lookup.
* `/gunnison [query]` — Gunnison County, CO 2026 Tax Lien parcels.
* `/5k` or `/budget` — Gunnison County, CO `\$5,000` budget bid plan.
* `/fulton [query]` — Fulton County, IN Sheriff Sale parcels (all 92 IN counties also live via `/in` and `/comp`).

### Maryland (`24` Jurisdictions — SDAT, Title Search & OTC Suite)
* `/lookup <address>` (aliases `/parcel`, `/search`) — Full Maryland SDAT dossier (zoning, dimensions, deed transfer history, tax status, and owner contact block).
* `/title <address or APN>` — Now works across **all 50 states + DC** (retains deep MD Liber/Folio, MDLandRec & Plats audit + appends the 5-point Pre-Buy Checklist; pass `deed:quitclaim|tax|special|warranty` to simulate risk).
* `/tax <address or APN>` — County property tax bill & OTC lien verification.
* `/offer <address or APN>` — Maryland investor offer & bidding strategy breakdown.
* `/save <address or APN>` — Saves full Maryland SDAT dossier directly to the Obsidian Wiki (`index.md` + `log.md`).
* `/grade` (or `/grades`) — Summary scorecard showing total Maryland OTC counts across Grades **A, B, C, D & F** (`LTV < 30%` counts included).
* `/gradea` | `/gradeb` | `/gradec` | `/graded` | `/gradef` *(also `/grade A`..`F`)* — Lists Maryland Title Confluence OTC tax lien deals filtered by letter grade, sorted by lowest LTV first.
  * Supports **pagination** (`/gradeb 2`), **full consolidated output** (`/gradea all`, `/gradeb all`), **low-LTV filter** (`/gradeb low` for `LTV < 30%`), and **city/zoning/street search** (`/gradeb Glen Burnie`, `/gradea Pasadena`).
  * Grades `B`, `C`, `D`, and `F` also print the top title risk factor (`⚠️`) under each parcel.
* `/deals [county]` — Top low-LTV OTC tax lien deals across Maryland (e.g., `/deals Kent`, `/deals Anne Arundel`).
* `/sync` — Live-crawls Maryland county websites & DocumentCenters for updated OTC tax lien lists.
* `/import <direct_file_url> [County]` OR **📎 Drop any `.csv`, `.xlsx`, or `.pdf` file directly into Telegram chat** (with county name in caption) to auto-parse, index, and SDAT-grade immediately!

### System & Utility Commands
* `/start` or `/help` — Displays the condensed in-chat command menu.

---

## 6. ⚡ Free Live GIS Coverage Summary (`12` States / `833` Counties Free)

| Tier | States | Counties | Free Live Data Included |
| :--- | :--- | :---: | :--- |
| **Tier 1 — Deep Specialized** | `MD, AR, IL, CO` | `265` | Live GIS + MD real recorded deed sales + AR POA/SID/sliver traps + IL 22 live county APIs + CO TylerHost + MD OTC/Title |
| **Tier 2 — Statewide Free GIS** | `CT, NC, WI, NJ, MN, IN, WV, VA` | `568` | Live statewide parcel polygons/attributes + **CT (169 towns) & NJ real recorded deed sales** + **CT SmartMLS `M:B:L` parser** + **NC/WI/MN live comps** + owner/mailing (`CT, NC, WI, NJ, WV`) |
| **Tier 3 — All Remaining States** | `38` States + `DC` | `2,310` | Official U.S. Census Geocoder (+ Nominatim) + live FEMA NFHL Flood + USFWS NWI Wetlands + 4-regime rules + Zillow/Redfin/SOS links + optional `REALIE_API_KEY` |
| **TOTAL NATIONWIDE** | **50 States + DC** | **`3,143`** | **100% U.S. County Coverage** |

---

## 7. 🌐 Web Platform URLs & Optional Render Environment Keys

* **Live Dashboard:** `https://maryland-tax-lien-otc-platform.onrender.com/`
* **50-State Registry JSON API:**
  * All states: `GET /api/states`
  * Filter by regime: `GET /api/states?regime=tax_lien` | `tax_deed` | `redeemable_deed` | `hybrid`
  * Single state: `GET /api/states?state=TX`
* **Live Shareable Comp Reports:**
  * `GET /comp?q=<Address_or_APN>` (Investor — includes 5-pt Checklist & Title Screen) | `&view=buyer` | `&view=seller` *(internal checklist stripped!)*
  * `GET /api/comp?q=<Address_or_APN>` (JSON API — `title_screen`, `contact`, `regime` stripped on `buyer`/`seller` views)
* **50-State Tier-1 Title Screen & Deed Hierarchy APIs:**
  * `GET /api/title?q=<Address_or_APN>&deed=<optional_hint>` *(JSON Tier-1 Title Screen + Auto-Filled 5-Pt Checklist)*
  * `GET /api/deed` *(JSON 5-Deed Protection Hierarchy & core 5 checks)*
* **Live Zero-Login Parcel Dossier:** `GET /parcel?q=<Address_or_APN>`
* **Health Check:** `GET /health` and `GET /ping`

### Optional Plug-and-Play API Keys (Add in Render → Environment)
| Env Variable | Cost | What It Unlocks Immediately |
| :--- | :--- | :--- |
| `TRACERFY_API_KEY` | `\$0.02–\$0.04/hit` (`\$10` ≈ `250–500` hits) | Live owner cell/landline phone numbers, DNC flags, and email addresses inside `/comp` and `/contact` (0 cost if no hit; cached locally). |
| `REALIE_API_KEY` | Usage-based (`Realie.ai`) | Live parcel owner, valuation, and 18-month recorded deed sale comps across all `3,143` counties (especially powerful in the 39 non-statewide-GIS states like `TX, FL, GA, CA, OH, PA, TN, SC`). |
| `CENSUS_API_KEY` | Free (`api.census.gov`) | Live U.S. Census ACS 5-year county median home value, median household income, and population stats. |
| `COMPANY_BRAND_NAME` | Free | Customizes brand header on Buyer & Seller share links (defaults to `Landsswap LLC`). |

---

## 🔗 Related Wiki Pages
* [[50-State Nationwide Tax Sale Bot Architecture]]
* [[50-State Statutory Tax Sale Matrix]]
* [[Automated Land Comp Report Engine]]
* [[Synthesis - Maryland SDAT and Tax Lien Telegram Intelligence Bot]]
* [[Disclosure vs Non-Disclosure States - Real Estate Comping Guide]]
* [[Arkansas Tax Deed and COSL Market]]
* [[Illinois Tax Lien Market - 31 Priority Counties]]
* [[Tax Lien and Deed Market Regimes]]
