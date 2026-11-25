# BiConnect Design System V2 — Modern Network Operations SaaS

**Version:** 2.0.0  
**Design Direction:** Modern Network Operations SaaS  
**Visual Style:** Utilitarian, dense, restrained, high-contrast, enterprise-grade, accessible (WCAG 2.1 AA)  
**Target Applications:** BiConnect Admin Dashboard (`admin-dashboard/`), Public Web (`public-web/`), Simulator UIs  

---

## 1. Design Philosophy & Direction

BiConnect V2 transitions the administration dashboard from an experimental prototype to a mission-critical **Network Operations Center (NOC) SaaS Console**.

### Core Tenets
1. **Operational Density:** High signal-to-noise ratio. Information is dense, structured, and immediately scannable without unnecessary whitespace.
2. **Restrained Aesthetics:** Zero generic AI-generated card soup, zero glassmorphism, zero decorative gradients, zero gratuitous shadows.
3. **Cryptographic & Financial Precision:** All identifiers, MAC addresses, and hashes are rendered in fixed-width tabular monospace. Monetary values use tabular numbers (`tabular-nums`) for vertical scanning.
4. **Safety & Provenance Clarity:** Every mock, simulation, or staged record is unambiguously badged. Real production credentials and vault databases are visibly safeguarded.

---

## 2. Color Palette & Semantic Tokens

```
==============================================================================
SEMANTIC COLOR SYSTEM (CSS CUSTOM PROPERTIES)
==============================================================================
```

### 2.1 Base Canvas & Neutral Surfaces
| Token | Hex | Role / Application |
| :--- | :--- | :--- |
| `--bg-canvas` | `#f8fafc` | Global background canvas (Slate 50) |
| `--bg-surface` | `#ffffff` | Primary panel, card, and modal background |
| `--bg-subtle` | `#f1f5f9` | Table header, secondary button, sub-panel (Slate 100) |
| `--bg-hover` | `#f8fafc` | Table row hover, list item hover |
| `--border-subtle`| `#e2e8f0` | Standard card and table borders (Slate 200) |
| `--border-strong`| `#cbd5e1` | Input focus borders, active tab lines (Slate 300) |

### 2.2 Dark Sidebar & Header Identity
| Token | Hex | Role / Application |
| :--- | :--- | :--- |
| `--sidebar-bg` | `#0f172a` | Deep Slate 900 for dark NOC sidebar |
| `--sidebar-surface`| `#1e293b`| Active nav item, category headers (Slate 800) |
| `--sidebar-text` | `#94a3b8` | Default nav link text (Slate 400) |
| `--sidebar-hover`| `#f8fafc` | Nav link hover text (Slate 50) |
| `--sidebar-active`| `#3b82f6`| Active nav indicator & accent (Blue 500) |

### 2.3 Semantic Status Colors
| State | Text Color | Background Color | Border / Ring | Semantic Meaning |
| :--- | :--- | :--- | :--- | :--- |
| **Success / Active** | `#065f46` (Emerald 800) | `#ecfdf5` (Emerald 50) | `#a7f3d0` | `PAID`, `AVAILABLE`, `COMPLETED`, `ONLINE`, `VERIFIED` |
| **Warning / Pending** | `#92400e` (Amber 800) | `#fffbeb` (Amber 50) | `#fde68a` | `PENDING`, `SETTLEMENT_VERIFICATION_PENDING`, `RESERVED`, `STOK_PILOT` |
| **Danger / Failed** | `#991b1b` (Red 800) | `#fef2f2` (Red 50) | `#fecaca` | `FAILED`, `CANCELLED`, `EXPIRED`, `INVALID`, `QUARANTINED`, `RAIN_FADE` |
| **Simulation / Mock** | `#3730a3` (Indigo 800) | `#eef2ff` (Indigo 50) | `#c7d2fe` | `MOCK`, `DRY_RUN`, `SIMULATION`, `SYNTHETIC`, `FIXTURE` |
| **Neutral / Unknown** | `#334155` (Slate 700) | `#f1f5f9` (Slate 100) | `#cbd5e1` | `UNKNOWN`, `READ_ONLY`, `DATA_INCOMPLETE`, `IDLE` |

---

## 3. Typography Scale

- **Primary Body Font:** `DM Sans`, sans-serif (Clean, readable, modern)
- **Heading Font:** `Plus Jakarta Sans`, sans-serif (Authoritative, geometric)
- **Monospace Font:** `JetBrains Mono`, `ui-monospace`, `Consolas`, monospace (Code, UUID, MAC, Hash)

| Scale Step | Size | Line Height | Tracking | Weight | Target Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `text-2xs` | 10px | 14px | +0.05em | 600/700 | Eyebrows, tiny status pills, keyboard shortcuts |
| `text-xs` | 11px | 16px | 0 | 500/600 | Table cells, timestamps, helper text, subtitles |
| `text-sm` | 13px | 18px | -0.01em | 400/500 | Body copy, form inputs, navigation links |
| `text-base` | 14px | 20px | -0.01em | 600 | Section headers, card titles, table headers |
| `text-lg` | 16px | 22px | -0.02em | 600 | Modal titles, primary page cards |
| `text-xl` | 20px | 26px | -0.02em | 700 | Page titles, primary dashboard headings |
| `text-2xl` | 24px | 30px | -0.03em | 700 | KPI summary numerals, monetary totals |
| `text-3xl` | 30px | 36px | -0.03em | 700 | Top-level executive metrics |

---

## 4. Spacing, Elevation & Corner Radii

### 4.1 Spacing Scale (4px Base Grid)
`4px` (0.25rem) · `8px` (0.5rem) · `12px` (0.75rem) · `16px` (1rem) · `20px` (1.25rem) · `24px` (1.5rem) · `32px` (2rem) · `40px` (2.5rem).

### 4.2 Radii Scale
- **Small (`6px`):** Buttons, form inputs, status badges, filter chips.
- **Medium (`10px`):** Panels, cards, modal dialogs, data table containers.
- **Large (`14px`):** Outer dashboard shells, application framing.

### 4.3 Elevation & Shadows
In a technical NOC interface, borders convey structure better than heavy drop shadows:
- **Default Card:** `border: 1px solid var(--border-subtle); box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);`
- **Hover Card:** `border-color: var(--border-strong); box-shadow: 0 4px 6px -1px rgba(15, 23, 42, 0.07);`
- **Modal Backdrop:** `background: rgba(15, 23, 42, 0.6); backdrop-filter: blur(4px);`

---

## 5. Responsive Grid & Breakpoints

```
[Mobile <640px] -> [Phablet/Tablet 640–768px] -> [Tablet/Small Laptop 768–1024px] -> [Desktop 1024–1440px] -> [Wide Monitor >1440px]
```

- **< 640px (Mobile):** Sidebar hidden off-canvas (drawer toggle via topbar), KPI grid 2 columns, table wrapped in horizontal scroll with swipe affordance or card view, filters stack vertically.
- **640px – 768px (Tablet Portrait):** Sidebar collapses to icon+label drawer, KPI grid 2–3 columns.
- **768px – 1024px (Tablet Landscape):** Sidebar docked (width 210px), KPI grid 3 columns, table font-size 11px.
- **1024px – 1440px (Standard Desktop):** Sidebar width 240px, KPI grid 3–4 columns, full horizontal data grids.
- **> 1440px (Wide Desktop):** Maximum content container 1600px, 6-column KPI overview grid.

---

## 6. Core Component Specifications

### 6.1 Status Badge Primitives (`<Badge />`)
A pill-shaped badge displaying authoritative state with an associated tone:
- `PAID` / `COMPLETED` / `AVAILABLE`: Emerald text on emerald-light bg.
- `PENDING` / `PENDING_PAYMENT`: Amber text on amber-light bg.
- `SETTLEMENT_VERIFICATION_PENDING`: Bold amber badge with shield warning icon.
- `FAILED` / `EXPIRED` / `CANCELLED`: Red text on red-light bg.
- `MOCK` / `DRY_RUN` / `SIMULATOR`: Indigo text on indigo-light bg.
- `STOP_SALE ACTIVE`: High-visibility amber pill with lock icon.

### 6.2 Data Tables (`<table />`)
- **Header:** Sticky `top: 0`, background `#f8fafc`, font 11px semi-bold, uppercase tracking +0.03em.
- **Rows:** Alternating subtle zebra or clean borders (`border-bottom: 1px solid #edf2f7`), height 44px, hover highlight `#f8fafc`.
- **Numbers:** Right-aligned with `tabular-nums`.
- **Identifiers:** Truncated with ellipsis, monospace font, copy icon button on hover.

### 6.3 KPI Metric Cards
Structured as:
```
┌──────────────────────────────────────────────┐
│ LABEL                                 [ICON] │
│ 1,280                                        │
│ Subtitle or contextual delta                 │
└──────────────────────────────────────────────┘
```
- Metric value: 24px bold (`#0f172a`).
- Icon: 32x32px square container with rounded corners and subtle semantic background.

### 6.4 Confirmation & Safety Modals
- **Trigger:** Explicit user action button.
- **Content:** Target entity ID, summary of action, explicit risk notice.
- **Guard:** If destructive or requires capability, requires typing confirmation note or operator key before the "Execute" button is enabled.
- **Dismissal:** Escape key, backdrop click, or Cancel button.

---

## 7. Accessibility (WCAG 2.1 AA) Compliance

1. **Color Contrast:** All body text maintains minimum 4.6:1 contrast ratio against backgrounds. All interactive buttons achieve at least 3.5:1 against adjacent elements.
2. **Keyboard Navigation:**
   - Visual focus rings: `outline: 2px solid #3b82f6; outline-offset: 2px;`
   - Modals trap Tab focus and return focus to triggering element upon close.
   - Skip link: Visible on Tab navigation (`#main`).
3. **Screen Reader Semantics:**
   - Tables use `<th scope="col">` and `<th scope="row">`.
   - Modals use `role="dialog"` and `aria-labelledby`.
   - Status indicators use `role="status"` or `aria-live="polite"`.
