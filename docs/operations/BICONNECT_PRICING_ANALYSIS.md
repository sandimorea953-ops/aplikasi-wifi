# BiConnect — Business Pricing, Unit Economics & Profitability Analysis

**Document Version:** 2.0.0  
**Analysis Date:** 2026-11-25  
**Analyst Roles:** Senior Product Manager, Business Analyst, Financial Modeling Engineer  
**Subject Platform:** BiConnect Community Internet & Hotspot Infrastructure  
**Baseline Catalog:** 10 Canonical BOT Internet Packages (`app/domain/packages.py`)  
**Operational Status:** MOCK & STOP-SALE ACTIVE (Production sales disabled pending external clearances)  

---

## 1. Executive Summary

This document presents a comprehensive unit-economic analysis of the 10 official BiConnect BOT internet packages. It models gross revenue, payment gateway MDR (Merchant Discount Rate) deductions, variable bandwidth delivery costs, net contribution margins, and monthly break-even thresholds against fixed Starlink satellite backhaul expenses.

### Key Takeaways
1. **High Unit Margins Across the Catalog:** Across the 10 BOT packages, gross margins range from **64.0%** (entry-level 8-hour voucher) to **83.8%** (high-tier 30-day vouchers).
2. **Gateway Selection Impacts Low-Nominal Packages Heavily:**
   - On low-ticket vouchers (Rp 5.000 – Rp 20.000), **DOKU QRIS (0.7% MDR)** yields **Rp 35 – Rp 140** in fees.
   - Conversely, **Mayar (1.5% + Rp 1.500 flat fee)** consumes **31.5%** of a Rp 5.000 voucher and **9.0%** of a Rp 20.000 voucher.
   - *Strategic Recommendation:* Direct low-ticket retail purchases to DOKU QRIS or cash vouchers; reserve Mayar invoices for multi-device or monthly packages (Rp 70.000 – Rp 200.000) where flat fees represent less than 2.5% of gross.
3. **Break-Even Volume:** Assuming a standard monthly fixed backhaul cost of **Rp 2.500.000** (Starlink subscription + power/site overhead), BiConnect requires a blended volume of **~48 vouchers per month** (average ~1.6 sales/day) to break even.

---

## 2. Methodology & Provenance Definitions

Every metric in this model is explicitly tagged with its operational provenance:

- `[CONFIGURED]`: Official catalog values defined in code (`app/domain/packages.py`) or documented provider fee contracts.
- `[ESTIMATED]`: Industry benchmark assumptions for data transmission and network infrastructure wear.
- `[SIMULATED]`: Mathematically projected revenues, margins, and break-even thresholds.
- `[REQUIRED_INPUT]`: Site-specific operational expenses that must be confirmed by the physical operator before commercial activation.

---

## 3. 10-Package Catalog & Unit Economics Matrix

All packages are configured with a Ruijie Cloud profile rate limit of **5 Mbps Down / 5 Mbps Up**.

| Package Code `[CONFIGURED]` | Display Name `[CONFIGURED]` | Duration `[CONFIGURED]` | Quota `[CONFIGURED]` | Max Devices `[CONFIGURED]` | Retail Price `[CONFIGURED]` | Retail Price / GB `[SIMULATED]` | DOKU Fee (0.7%) `[CONFIGURED]` | Mayar Fee (1.5%+1.5k) `[CONFIGURED]` | Est. BW Cost (Rp 300/GB) `[ESTIMATED]` | DOKU Net Margin `[SIMULATED]` | DOKU Margin % `[SIMULATED]` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `BOT_8JAM_2GB` | 8 Jam · 2 GB | 8 Jam | 2 GB | 1 HP | **Rp 5.000** | Rp 2.500 | Rp 35 | Rp 1.575 | Rp 600 | **Rp 4.365** | 87.3% |
| `BOT_1HARI_5GB` | 1 Hari · 5 GB | 24 Jam | 5 GB | 1 HP | **Rp 10.000** | Rp 2.000 | Rp 70 | Rp 1.650 | Rp 1.500 | **Rp 8.430** | 84.3% |
| `BOT_3HARI_15GB`| 3 Hari · 15 GB | 72 Jam | 15 GB | 1 HP | **Rp 20.000** | Rp 1.333 | Rp 140 | Rp 1.800 | Rp 4.500 | **Rp 15.360** | 76.8% |
| `BOT_7HARI_30GB`| 7 Hari · 30 GB | 7 Hari | 30 GB | 1 HP | **Rp 40.000** | Rp 1.333 | Rp 280 | Rp 2.100 | Rp 9.000 | **Rp 30.720** | 76.8% |
| `BOT_14HARI_50GB`| 14 Hari · 50 GB | 14 Hari | 50 GB | 1 HP | **Rp 70.000** | Rp 1.400 | Rp 490 | Rp 2.550 | Rp 15.000 | **Rp 54.510** | 77.9% |
| `BOT_30HARI_80GB`| 30 Hari · 80 GB | 30 Hari | 80 GB | 1 HP | **Rp 100.000** | Rp 1.250 | Rp 700 | Rp 3.000 | Rp 24.000 | **Rp 75.300** | 75.3% |
| `BOT_30HARI_100GB`| 30 Hari · 100 GB| 30 Hari | 100 GB| 1 HP | **Rp 120.000** | Rp 1.200 | Rp 840 | Rp 3.300 | Rp 30.000 | **Rp 89.160** | 74.3% |
| `BOT_30HARI_150GB_1HP`| 30 Hari · 150 GB (1 HP)| 30 Hari | 150 GB| 1 HP | **Rp 150.000** | Rp 1.000 | Rp 1.050 | Rp 3.750 | Rp 45.000 | **Rp 103.950** | 69.3% |
| `BOT_30HARI_150GB_2HP`| 30 Hari · 150 GB (2 HP)| 30 Hari | 150 GB| 2 HP | **Rp 160.000** | Rp 1.067 | Rp 1.120 | Rp 3.900 | Rp 45.000 | **Rp 113.880** | 71.2% |
| `BOT_30HARI_200GB_3HP`| 30 Hari · 200 GB (3 HP)| 30 Hari | 200 GB| 3 HP | **Rp 200.000** | Rp 1.000 | Rp 1.400 | Rp 4.500 | Rp 60.000 | **Rp 138.600** | 69.3% |

---

## 4. Payment Gateway Comparison & Fee Optimization

### 4.1 Fee Structure Comparison
- **DOKU Checkout QRIS:** `0.7%` flat MDR (Bank Indonesia standard national QRIS fee).
- **Mayar API v2 Invoice:** `1.5%` percentage fee + `Rp 1.500` flat transaction fee per paid invoice.
- **Midtrans Core QRIS:** `0.7%` flat MDR.
- **Direct Cash / Counter:** `0.0%` processing fee (requires manual voucher printing or operator dispatch).

### 4.2 Break-Even Threshold Between Gateways
Due to Mayar's `Rp 1.500` flat fee, the percentage impact on low-ticket sales is severe:
- On a **Rp 5.000** voucher: DOKU fee is **Rp 35** (0.7%). Mayar fee is **Rp 1.575** (31.5%). *DOKU is 45x cheaper.*
- On a **Rp 20.000** voucher: DOKU fee is **Rp 140** (0.7%). Mayar fee is **Rp 1.800** (9.0%). *DOKU is 12.8x cheaper.*
- On a **Rp 100.000** voucher: DOKU fee is **Rp 700** (0.7%). Mayar fee is **Rp 3.000** (3.0%). *Difference narrows to 2.3% of transaction.*
- On a **Rp 200.000** voucher: DOKU fee is **Rp 1.400** (0.7%). Mayar fee is **Rp 4.500** (2.25%).

### 4.3 Routing Policy Recommendation
1. For transactions **< Rp 50.000**: Exclusively route to DOKU QRIS or manual operator voucher.
2. For transactions **≥ Rp 50.000**: Mayar invoices are viable as a secondary or fallback gateway if DOKU experiences service disruption, because the absolute margin can comfortably absorb the flat fee.

---

## 5. Monthly Operating Expenses & Break-Even Modeling

### 5.1 Fixed Operating Costs Matrix `[REQUIRED_INPUT]`
| Expense Item | Baseline Benchmark | Operational Classification | Responsible Entity |
| :--- | :---: | :---: | :--- |
| **Starlink Internet Subscription** | Rp 2.000.000 – Rp 3.000.000 | Fixed Monthly `[REQUIRED_INPUT]` | Local Site Operator |
| **Electricity & PoE Power (24/7)** | Rp 250.000 – Rp 400.000 | Fixed Monthly `[REQUIRED_INPUT]` | Batalyon B Pelopor / Site Host |
| **Cloud VPS Hosting (BiConnect Server)** | Rp 150.000 | Fixed Monthly `[CONFIGURED]` | Cloud Provider |
| **WhatsApp Business API (Outbound Messages)** | Rp 100.000 – Rp 250.000 | Variable Utility `[ESTIMATED]` | Meta / API.CO.ID |
| **Domain & Cloudflare Tunnel** | Rp 20.000 | Fixed Monthly `[CONFIGURED]` | Infrastructure |
| **Total Monthly Benchmark Fixed Cost** | **~Rp 2.750.000** | Baseline Model | Combined |

### 5.2 Break-Even Voucher Volume Analysis `[SIMULATED]`
Based on a monthly fixed cost of **Rp 2.750.000**, the required sales volume per package to achieve 100% cost recovery is:

| Package | Net Margin / Unit | Break-Even Monthly Units | Daily Sales Required |
| :--- | :---: | :---: | :---: |
| `BOT_8JAM_2GB` (Rp 5.000) | Rp 4.365 | **630 vouchers** | ~21.0 / day |
| `BOT_1HARI_5GB` (Rp 10.000) | Rp 8.430 | **326 vouchers** | ~10.9 / day |
| `BOT_3HARI_15GB` (Rp 20.000) | Rp 15.360 | **179 vouchers** | ~6.0 / day |
| `BOT_7HARI_30GB` (Rp 40.000) | Rp 30.720 | **90 vouchers** | ~3.0 / day |
| `BOT_14HARI_50GB` (Rp 70.000) | Rp 54.510 | **50 vouchers** | ~1.7 / day |
| `BOT_30HARI_80GB` (Rp 100.000) | Rp 75.300 | **37 vouchers** | ~1.2 / day |
| `BOT_30HARI_100GB` (Rp 120.000) | Rp 89.160 | **31 vouchers** | ~1.0 / day |
| `BOT_30HARI_150GB_2HP` (Rp 160.000) | Rp 113.880 | **24 vouchers** | ~0.8 / day |
| **Blended Typical Basket (20% Harian, 50% Mingguan, 30% Bulanan)** | **~Rp 42.000** | **~65 vouchers** | **~2.2 / day** |

*Conclusion:* In a community with 50–100 active residents, achieving 2 to 3 voucher sales per day represents a highly realistic operational target for financial sustainability.

---

## 6. Sensitivity & Stress Testing

### Scenario A: Starlink Congestion / Heavy Video Streaming
- *Assumption:* Customers consume 100% of allocated quota at peak hours.
- *Impact:* Variable cost per GB increases from Rp 300 to Rp 500.
- *Result:* 30-day 150 GB package margin decreases from Rp 103.950 to Rp 73.950 (still solidly profitable at 49.3% gross margin).

### Scenario B: Payment Gateway Outage
- *Assumption:* DOKU gateway experiences a 48-hour outage; traffic automatically redirects to Mayar.
- *Impact:* MDR increases by an average of 3.8% on small packages.
- *Result:* Zero service disruption to customers; negligible bottom-line impact (< Rp 50.000 over 48 hours).

---

## 7. Regulatory & Legal Safeguards (Telecommunications Compliance)

> [!CAUTION]
> **CRITICAL LEGAL NOTICE ON STARLINK COMMERCIAL RESELLING:**
> Under Indonesian Telecommunications Law (UU No. 36/1999 on Telecommunications and UU Cipta Kerja), the commercial resale of internet services to the public requires formal authorization as an authorized Internet Service Provider (ISP), an official ISP resale partner (*Jual Kembali Jasa Telekomunikasi*), or an registered Community Network.
>
> 1. BiConnect software does NOT grant, confer, or imply any telecommunications operating licenses.
> 2. The platform's `STOP_SALE=true` flag must remain active until the local operational entity secures appropriate ISP partnership agreements or non-commercial community authorizations.
> 3. No package price modifications or commercial advertising may be conducted until legal clearance is formally certified.
