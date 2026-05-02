"""
SanitizeMe — PDF Report Generator

Produces a polished, branded PDF with:
  • Risk gauge (colour-coded)
  • Pie chart  — accounts by sector
  • Bar chart  — accounts by deletion difficulty
  • Breach section with severity badges
  • Found-accounts table with opt-out links
  • Phone exposure summary
  • Prioritised action checklist
  • Legal basis note (GDPR / CCPA / DPDP)
"""

import io
from datetime import datetime
from collections import Counter, defaultdict
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm, cm
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, Image, KeepTogether,
)
from reportlab.platypus.flowables import Flowable

router = APIRouter()

# ─── Brand colours ────────────────────────────────────────────────────────────
BRAND_BG       = colors.HexColor("#0f172a")   # slate-950
BRAND_ACCENT   = colors.HexColor("#6366f1")   # indigo-500
BRAND_GREEN    = colors.HexColor("#22c55e")
BRAND_YELLOW   = colors.HexColor("#f59e0b")
BRAND_RED      = colors.HexColor("#ef4444")
BRAND_ORANGE   = colors.HexColor("#f97316")
BRAND_MUTED    = colors.HexColor("#64748b")
WHITE          = colors.white
LIGHT_GRAY     = colors.HexColor("#f1f5f9")
MID_GRAY       = colors.HexColor("#cbd5e1")

DIFF_COLORS = {
    "EASY":      "#22c55e",
    "MEDIUM":    "#f59e0b",
    "HARD":      "#f97316",
    "VERY_HARD": "#ef4444",
}

SECTOR_COLORS = [
    "#6366f1","#8b5cf6","#ec4899","#f43f5e",
    "#f97316","#f59e0b","#22c55e","#14b8a6",
    "#06b6d4","#3b82f6","#a855f7","#10b981",
    "#84cc16","#ef4444","#64748b","#0ea5e9",
    "#d946ef","#fb923c","#4ade80","#38bdf8",
]

# ─── Request schema ────────────────────────────────────────────────────────────
class ReportRequest(BaseModel):
    email_scan:  dict[str, Any] | None = None
    phone_scan:  dict[str, Any] | None = None
    subject_email: str = ""
    subject_phone: str = ""

# ─── Matplotlib helpers ────────────────────────────────────────────────────────

def _fig_to_image(fig: plt.Figure, width_mm: float, height_mm: float) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight",
                facecolor="white", edgecolor="none")
    buf.seek(0)
    plt.close(fig)
    return Image(buf, width=width_mm * mm, height=height_mm * mm)


def _pie_chart(labels: list[str], values: list[int], title: str,
               w: float = 90, h: float = 75) -> Image:
    fig, ax = plt.subplots(figsize=(6, 5))
    fig.patch.set_facecolor("white")

    used_colors = [SECTOR_COLORS[i % len(SECTOR_COLORS)] for i in range(len(labels))]
    wedges, texts, autotexts = ax.pie(
        values, labels=None, colors=used_colors,
        autopct=lambda p: f"{p:.0f}%" if p > 4 else "",
        startangle=140, pctdistance=0.75,
        wedgeprops=dict(linewidth=1.5, edgecolor="white"),
    )
    for at in autotexts:
        at.set_fontsize(7)
        at.set_color("white")
        at.set_fontweight("bold")

    # Legend (outside)
    ax.legend(
        wedges, [f"{l} ({v})" for l, v in zip(labels, values)],
        loc="center left", bbox_to_anchor=(1.0, 0.5),
        fontsize=7, frameon=False,
    )
    ax.set_title(title, fontsize=10, fontweight="bold", pad=10, color="#0f172a")
    plt.tight_layout()
    return _fig_to_image(fig, w, h)


def _bar_chart(labels: list[str], values: list[int], bar_colors: list[str],
               title: str, w: float = 100, h: float = 60) -> Image:
    fig, ax = plt.subplots(figsize=(7, 4))
    fig.patch.set_facecolor("white")
    bars = ax.barh(labels, values, color=bar_colors, height=0.55,
                   edgecolor="white", linewidth=1)
    for bar, val in zip(bars, values):
        ax.text(bar.get_width() + 0.2, bar.get_y() + bar.get_height() / 2,
                str(val), va="center", ha="left", fontsize=9, fontweight="bold",
                color="#0f172a")
    ax.set_xlim(0, max(values) * 1.25 if values else 1)
    ax.set_title(title, fontsize=10, fontweight="bold", color="#0f172a")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=9)
    ax.tick_params(axis="x", length=0, labelbottom=False)
    ax.set_facecolor("white")
    plt.tight_layout()
    return _fig_to_image(fig, w, h)


def _risk_gauge(score: int, w: float = 70, h: float = 50) -> Image:
    fig, ax = plt.subplots(figsize=(5, 3.5), subplot_kw=dict(aspect="equal"))
    fig.patch.set_facecolor("white")

    # Semi-circle gauge
    theta = np.linspace(np.pi, 0, 300)
    segments = [
        (np.linspace(np.pi, 2.25, 60),       "#22c55e"),   # LOW
        (np.linspace(2.25, 1.5, 60),           "#f59e0b"),  # MED
        (np.linspace(1.5, 0.75, 60),           "#f97316"),  # HIGH
        (np.linspace(0.75, 0, 60),             "#ef4444"),  # CRIT
    ]
    for seg_theta, col in segments:
        x_outer = np.cos(seg_theta)
        y_outer = np.sin(seg_theta)
        x_inner = 0.6 * np.cos(seg_theta)
        y_inner = 0.6 * np.sin(seg_theta)
        xs = np.concatenate([x_outer, x_inner[::-1]])
        ys = np.concatenate([y_outer, y_inner[::-1]])
        ax.fill(xs, ys, color=col, alpha=0.9)

    # Needle
    needle_angle = np.pi - (score / 100) * np.pi
    nx = 0.72 * np.cos(needle_angle)
    ny = 0.72 * np.sin(needle_angle)
    ax.annotate("", xy=(nx, ny), xytext=(0, 0),
                arrowprops=dict(arrowstyle="-|>", color="#0f172a",
                                lw=2.5, mutation_scale=15))
    ax.plot(0, 0, "o", color="#0f172a", markersize=8, zorder=5)

    # Score text
    risk_label, risk_col = (
        ("LOW", "#22c55e") if score < 30 else
        ("MEDIUM", "#f59e0b") if score < 60 else
        ("HIGH", "#f97316") if score < 80 else
        ("CRITICAL", "#ef4444")
    )
    ax.text(0, -0.25, str(score), ha="center", va="center",
            fontsize=28, fontweight="bold", color=risk_col)
    ax.text(0, -0.48, risk_label, ha="center", va="center",
            fontsize=11, fontweight="bold", color=risk_col)
    ax.text(0, -0.63, "Risk Score", ha="center", va="center",
            fontsize=8, color="#64748b")

    ax.set_xlim(-1.15, 1.15)
    ax.set_ylim(-0.75, 1.1)
    ax.axis("off")
    plt.tight_layout()
    return _fig_to_image(fig, w, h)

# ─── ReportLab custom flowable: colour badge ───────────────────────────────────
class Badge(Flowable):
    def __init__(self, text: str, bg: str = "#6366f1", fg: str = "#ffffff",
                 font_size: int = 7, padding: int = 3):
        super().__init__()
        self.text = text
        self.bg   = colors.HexColor(bg)
        self.fg   = colors.HexColor(fg)
        self.font_size = font_size
        self.padding   = padding
        self.width  = len(text) * (font_size * 0.55) + padding * 2
        self.height = font_size + padding * 2

    def draw(self):
        self.canv.setFillColor(self.bg)
        self.canv.roundRect(0, 0, self.width, self.height, radius=3, fill=1, stroke=0)
        self.canv.setFillColor(self.fg)
        self.canv.setFont("Helvetica-Bold", self.font_size)
        self.canv.drawCentredString(self.width / 2, self.padding + 0.5, self.text)

# ─── PDF builder ──────────────────────────────────────────────────────────────

def _styles():
    s = getSampleStyleSheet()

    def add(name, **kw):
        s.add(ParagraphStyle(name=name, **kw))

    add("Cover",    fontSize=28, leading=34, alignment=TA_CENTER, fontName="Helvetica-Bold",
        textColor=WHITE, spaceAfter=6)
    add("CoverSub", fontSize=13, alignment=TA_CENTER, fontName="Helvetica",
        textColor=colors.HexColor("#94a3b8"), spaceAfter=4)
    add("H1",       fontSize=16, fontName="Helvetica-Bold", spaceAfter=4,
        textColor=colors.HexColor("#1e293b"), spaceBefore=12)
    add("H2",       fontSize=12, fontName="Helvetica-Bold", spaceAfter=3,
        textColor=colors.HexColor("#1e293b"), spaceBefore=8)
    add("Body",     fontSize=9, fontName="Helvetica",
        textColor=colors.HexColor("#334155"), leading=14, spaceAfter=2)
    add("Small",    fontSize=7.5, fontName="Helvetica",
        textColor=colors.HexColor("#64748b"), leading=11, spaceAfter=2)
    add("Action",   fontSize=9, fontName="Helvetica-Bold",
        textColor=colors.HexColor("#1e293b"), leading=13, spaceAfter=1,
        leftIndent=12, bulletIndent=0)
    add("URL",      fontSize=7.5, fontName="Helvetica",
        textColor=colors.HexColor("#6366f1"), leading=11, spaceAfter=1,
        leftIndent=12)
    add("Footer",   fontSize=7, fontName="Helvetica",
        textColor=colors.HexColor("#94a3b8"), alignment=TA_CENTER)
    return s


def _header_footer(canvas, doc):
    canvas.saveState()
    # Top stripe
    canvas.setFillColor(BRAND_BG)
    canvas.rect(0, A4[1] - 14 * mm, A4[0], 14 * mm, fill=1, stroke=0)
    canvas.setFillColor(WHITE)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(20 * mm, A4[1] - 9 * mm, "SanitizeMe")
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#94a3b8"))
    canvas.drawRightString(A4[0] - 20 * mm, A4[1] - 9 * mm,
                           f"Privacy Report — {datetime.now().strftime('%d %b %Y')}")
    # Bottom
    canvas.setFillColor(colors.HexColor("#94a3b8"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(A4[0] / 2, 8 * mm,
                             f"Page {doc.page}  •  Confidential  •  sanitizeme.app")
    canvas.restoreState()


def _cover_page(story, styles, email: str, phone: str, risk: int,
                found: int, breaches: int, brokers: int):
    # Full-bleed dark background via a big coloured table
    cover_data = [[""]]
    cover_table = Table(cover_data,
                        colWidths=[A4[0] - 40 * mm],
                        rowHeights=[240 * mm])
    cover_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND_BG),
        ("TOPPADDING",    (0,0),(-1,-1), 30*mm),
        ("BOTTOMPADDING", (0,0),(-1,-1), 20*mm),
    ]))
    story.append(cover_table)
    story.append(Spacer(1, -220 * mm))   # overlay content on top

    story.append(Paragraph("🔒 SanitizeMe", styles["Cover"]))
    story.append(Paragraph("Digital Privacy & Data Exposure Report", styles["CoverSub"]))
    story.append(Spacer(1, 8 * mm))

    # Risk gauge
    story.append(_risk_gauge(risk, w=65, h=48))
    story.append(Spacer(1, 4 * mm))

    # Summary boxes
    stat_data = [[
        Paragraph(f"<b>{found}</b><br/><font size='8'>Accounts Found</font>",
                  ParagraphStyle("sc", fontSize=14, fontName="Helvetica-Bold",
                                 alignment=TA_CENTER, textColor=WHITE, leading=18)),
        Paragraph(f"<b>{breaches}</b><br/><font size='8'>Data Breaches</font>",
                  ParagraphStyle("sc", fontSize=14, fontName="Helvetica-Bold",
                                 alignment=TA_CENTER, textColor=WHITE, leading=18)),
        Paragraph(f"<b>{brokers}</b><br/><font size='8'>Data Brokers</font>",
                  ParagraphStyle("sc", fontSize=14, fontName="Helvetica-Bold",
                                 alignment=TA_CENTER, textColor=WHITE, leading=18)),
    ]]
    t = Table(stat_data, colWidths=[50 * mm] * 3)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#4f46e5")),
        ("BACKGROUND", (1,0), (1,-1), colors.HexColor("#dc2626")),
        ("BACKGROUND", (2,0), (2,-1), colors.HexColor("#0f766e")),
        ("TOPPADDING",    (0,0),(-1,-1), 10),
        ("BOTTOMPADDING", (0,0),(-1,-1), 10),
        ("ROUNDEDCORNERS", (0,0),(-1,-1), [6,6,6,6]),
        ("BOX",          (0,0),(-1,-1), 1, BRAND_BG),
        ("INNERGRID",    (0,0),(-1,-1), 1, BRAND_BG),
    ]))
    story.append(t)
    story.append(Spacer(1, 6 * mm))

    # Subject info
    info_style = ParagraphStyle("ci", fontSize=9, fontName="Helvetica",
                                alignment=TA_CENTER, textColor=colors.HexColor("#94a3b8"),
                                leading=14)
    if email:
        story.append(Paragraph(f"Email: <b><font color='#c7d2fe'>{email}</font></b>", info_style))
    if phone:
        story.append(Paragraph(f"Phone: <b><font color='#c7d2fe'>{phone}</font></b>", info_style))
    story.append(Paragraph(
        f"Generated: <b><font color='#c7d2fe'>{datetime.now().strftime('%d %B %Y, %H:%M')}</font></b>",
        info_style))
    story.append(PageBreak())


def _section(story, styles, title: str):
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_ACCENT,
                             spaceAfter=3 * mm))
    story.append(Paragraph(title, styles["H1"]))


def _breach_cards(story, styles, breaches: list[dict]):
    if not breaches:
        story.append(Paragraph("✅  No data breaches found for this email address.", styles["Body"]))
        return

    for b in breaches:
        name  = b.get("name", b.get("Title", "Unknown"))
        date  = b.get("BreachDate", b.get("breach_date", "Unknown"))
        pwn   = b.get("PwnCount", b.get("pwn_count", "?"))
        dc    = b.get("DataClasses", b.get("data_classes", []))
        desc  = b.get("Description", b.get("description", ""))

        if isinstance(pwn, int) and pwn > 0:
            pwn_str = f"{pwn:,}"
        else:
            pwn_str = str(pwn)

        # Severity colour
        sev_col = "#ef4444"
        if "Password" not in " ".join(dc if isinstance(dc, list) else []):
            sev_col = "#f97316"

        card_data = [[
            Paragraph(f"<b>{name}</b>", ParagraphStyle("bn", fontSize=11,
                fontName="Helvetica-Bold", textColor=colors.HexColor("#1e293b"))),
            Paragraph(f"<b>{pwn_str}</b><br/><font size='7'>records exposed</font>",
                ParagraphStyle("bp", fontSize=11, fontName="Helvetica-Bold",
                               alignment=TA_RIGHT, textColor=colors.HexColor(sev_col), leading=14)),
        ],[
            Paragraph(f"Date: {date}", styles["Small"]),
            Paragraph("", styles["Small"]),
        ],[
            Paragraph(
                f"Exposed data: <b>{', '.join(dc) if isinstance(dc, list) and dc else 'See breach details'}</b>",
                ParagraphStyle("bdc", fontSize=8, fontName="Helvetica",
                               textColor=colors.HexColor("#ef4444"), leading=12)),
            Paragraph("", styles["Small"]),
        ]]
        card = Table(card_data, colWidths=[120 * mm, 40 * mm])
        card.setStyle(TableStyle([
            ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor("#fef2f2")),
            ("TOPPADDING",    (0,0),(-1,-1), 6),
            ("BOTTOMPADDING", (0,0),(-1,-1), 4),
            ("LEFTPADDING",   (0,0),(-1,-1), 8),
            ("RIGHTPADDING",  (0,0),(-1,-1), 8),
            ("BOX",           (0,0),(-1,-1), 1.5, colors.HexColor(sev_col)),
            ("SPAN",          (0,1),(1,1)),
            ("SPAN",          (0,2),(1,2)),
            ("VALIGN",        (0,0),(-1,-1), "TOP"),
        ]))
        story.append(card)
        story.append(Spacer(1, 3 * mm))


def _accounts_table(story, styles, accounts: list[dict]):
    if not accounts:
        story.append(Paragraph("No accounts confirmed.", styles["Body"]))
        return

    header = ["Service", "Category", "Difficulty", "Opt-Out URL", "Via"]
    col_w  = [45*mm, 28*mm, 22*mm, 54*mm, 18*mm]

    rows = [header]
    for a in accounts[:80]:   # cap at 80 for page length
        diff  = (a.get("delete_difficulty") or a.get("difficulty") or "?").upper()
        diff_col = DIFF_COLORS.get(diff, "#64748b")
        url = a.get("delete_url") or a.get("opt_out_url") or "—"
        rows.append([
            Paragraph(f"<b>{a.get('service','?')}</b>",
                      ParagraphStyle("tc", fontSize=8, fontName="Helvetica-Bold",
                                     textColor=colors.HexColor("#1e293b"))),
            Paragraph(a.get("category", a.get("sector","—")),
                      ParagraphStyle("tc2", fontSize=7.5, fontName="Helvetica",
                                     textColor=colors.HexColor("#64748b"))),
            Paragraph(f"<b>{diff}</b>",
                      ParagraphStyle("td", fontSize=7.5, fontName="Helvetica-Bold",
                                     textColor=colors.HexColor(diff_col))),
            Paragraph(f'<link href="{url}"><font color="#6366f1">{url[:48]}{"…" if len(url)>48 else ""}</font></link>',
                      ParagraphStyle("tu", fontSize=7, fontName="Helvetica",
                                     textColor=colors.HexColor("#6366f1"), leading=10)),
            Paragraph(a.get("source","—"),
                      ParagraphStyle("ts", fontSize=7, fontName="Helvetica",
                                     textColor=colors.HexColor("#94a3b8"))),
        ])

    t = Table(rows, colWidths=col_w, repeatRows=1)
    t.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",    (0,0),(-1,0),  BRAND_BG),
        ("TEXTCOLOR",     (0,0),(-1,0),  WHITE),
        ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0),(-1,0),  8),
        ("ALIGN",         (0,0),(-1,0),  "CENTER"),
        ("TOPPADDING",    (0,0),(-1,-1), 4),
        ("BOTTOMPADDING", (0,0),(-1,-1), 4),
        ("LEFTPADDING",   (0,0),(-1,-1), 5),
        ("RIGHTPADDING",  (0,0),(-1,-1), 5),
        # Alternating rows
        ("ROWBACKGROUNDS",(0,1),(-1,-1), [WHITE, LIGHT_GRAY]),
        ("LINEBELOW",     (0,0),(-1,-1), 0.25, MID_GRAY),
        ("VALIGN",        (0,0),(-1,-1), "TOP"),
    ]))
    story.append(t)


def _action_checklist(story, styles, actions: list[dict]):
    for i, act in enumerate(actions, 1):
        priority = act.get("priority", "medium").upper()
        emoji = "🔴" if priority == "HIGH" else "🟡" if priority == "MEDIUM" else "🟢"
        story.append(Paragraph(
            f"{emoji}  <b>Step {i}:</b> {act.get('action','')}",
            styles["Action"]))
        url = act.get("url","")
        if url:
            story.append(Paragraph(
                f'→ <link href="{url}"><font color="#6366f1">{url}</font></link>',
                styles["URL"]))
        note = act.get("note","")
        if note:
            story.append(Paragraph(note, styles["Small"]))
        story.append(Spacer(1, 2 * mm))


def build_pdf(req: ReportRequest) -> io.BytesIO:
    buf    = io.BytesIO()
    styles = _styles()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=20 * mm,  bottomMargin=16 * mm,
        title="SanitizeMe Privacy Report",
        author="SanitizeMe",
    )

    story = []

    # ── Gather data ────────────────────────────────────────────────────────────
    es = req.email_scan or {}
    ps = req.phone_scan or {}

    summary       = es.get("summary", {})
    found_accts   = es.get("found_accounts", [])
    breaches      = es.get("breaches", [])
    phone_result  = ps.get("result", ps)
    actions_email = es.get("immediate_actions", summary.get("immediate_actions", []))
    actions_phone = (phone_result.get("deletion_guide") or [])

    total_found   = summary.get("total_found", len(found_accts))
    total_breach  = summary.get("total_breaches", len(breaches))
    total_broker  = summary.get("data_brokers_to_optout", 0)
    risk_score    = phone_result.get("risk_score", 0)

    # Combined risk
    breach_bump   = min(total_breach * 15, 45)
    acct_bump     = min(total_found // 5, 20)
    risk_score    = min(risk_score + breach_bump + acct_bump, 100)

    # ── Cover ──────────────────────────────────────────────────────────────────
    _cover_page(story, styles,
                email=req.subject_email or es.get("email",""),
                phone=req.subject_phone or phone_result.get("phone",""),
                risk=risk_score,
                found=total_found,
                breaches=total_breach,
                brokers=total_broker)

    # ── Charts page ────────────────────────────────────────────────────────────
    _section(story, styles, "📊  Exposure Overview")

    # Pie — accounts by sector/category
    cat_counter = Counter()
    for a in found_accts:
        cat = a.get("category") or a.get("sector") or "other"
        cat_counter[cat.replace("_", " ").title()] += 1
    if cat_counter:
        pie = _pie_chart(
            list(cat_counter.keys()), list(cat_counter.values()),
            "Accounts Found by Category", w=100, h=80)
        story.append(pie)

    # Bar — difficulty
    diff_counter = Counter()
    for a in found_accts:
        d = (a.get("delete_difficulty") or a.get("difficulty") or "unknown").upper()
        diff_counter[d] += 1
    if diff_counter:
        labels = list(diff_counter.keys())
        vals   = list(diff_counter.values())
        bcols  = [DIFF_COLORS.get(l, "#64748b") for l in labels]
        bar = _bar_chart(labels, vals, bcols,
                         "Accounts by Deletion Difficulty", w=120, h=55)
        story.append(bar)

    # Quick stat table
    stat_rows = [
        ["Metric", "Value"],
        ["Total accounts found",          str(total_found)],
        ["Confirmed via forgot-password", str(sum(1 for a in found_accts if a.get("source")=="holehe"))],
        ["Found via username search",     str(sum(1 for a in found_accts if a.get("source") in ("sherlock","maigret","whatsmyname")))],
        ["Data breaches",                 str(total_breach)],
        ["Data brokers holding data",     str(total_broker)],
        ["Phone spam reports",            str(phone_result.get("spam_reports", 0))],
    ]
    st = Table(stat_rows, colWidths=[100 * mm, 60 * mm])
    st.setStyle(TableStyle([
        ("BACKGROUND",    (0,0),(-1,0),  BRAND_ACCENT),
        ("TEXTCOLOR",     (0,0),(-1,0),  WHITE),
        ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
        ("ROWBACKGROUNDS",(0,1),(-1,-1), [WHITE, LIGHT_GRAY]),
        ("FONTSIZE",      (0,0),(-1,-1), 9),
        ("TOPPADDING",    (0,0),(-1,-1), 5),
        ("BOTTOMPADDING", (0,0),(-1,-1), 5),
        ("LEFTPADDING",   (0,0),(-1,-1), 8),
        ("LINEBELOW",     (0,0),(-1,-1), 0.3, MID_GRAY),
        ("BOX",           (0,0),(-1,-1), 1, MID_GRAY),
    ]))
    story.append(Spacer(1, 4 * mm))
    story.append(st)

    # ── Breach section ─────────────────────────────────────────────────────────
    story.append(PageBreak())
    _section(story, styles, "🔓  Data Breaches")
    story.append(Paragraph(
        "Your email address was found in the following breach databases. "
        "Change passwords immediately for all affected services and enable 2FA.",
        styles["Body"]))
    story.append(Spacer(1, 3 * mm))
    _breach_cards(story, styles, breaches)

    # ── Accounts found ─────────────────────────────────────────────────────────
    story.append(PageBreak())
    _section(story, styles, f"📋  Found Accounts ({total_found})")
    story.append(Paragraph(
        "The following accounts were detected using multiple OSINT methods. "
        "Click the Opt-Out URL to start the deletion process for each service.",
        styles["Body"]))
    story.append(Spacer(1, 3 * mm))
    _accounts_table(story, styles, found_accts)

    # ── Phone section ──────────────────────────────────────────────────────────
    if phone_result.get("phone"):
        story.append(PageBreak())
        _section(story, styles, "📱  Phone Number Exposure")

        phone_info = [
            ["Phone Number",   phone_result.get("phone","—")],
            ["Country",        phone_result.get("country","—")],
            ["Carrier",        phone_result.get("carrier_name","—")],
            ["Line Type",      phone_result.get("line_type") or "Mobile"],
            ["Spam Score",     str(phone_result.get("spam_score", 0))],
            ["Spam Reports",   str(phone_result.get("spam_reports", 0))],
            ["Is Spam Number", "YES ⚠️" if phone_result.get("is_spam") else "No"],
        ]
        pt = Table(phone_info, colWidths=[60*mm, 100*mm])
        pt.setStyle(TableStyle([
            ("BACKGROUND",    (0,0),(-1,-1), LIGHT_GRAY),
            ("BACKGROUND",    (0,0),(0,-1),  colors.HexColor("#e2e8f0")),
            ("FONTNAME",      (0,0),(0,-1),  "Helvetica-Bold"),
            ("FONTSIZE",      (0,0),(-1,-1), 9),
            ("TOPPADDING",    (0,0),(-1,-1), 5),
            ("BOTTOMPADDING", (0,0),(-1,-1), 5),
            ("LEFTPADDING",   (0,0),(-1,-1), 8),
            ("LINEBELOW",     (0,0),(-1,-1), 0.3, MID_GRAY),
            ("BOX",           (0,0),(-1,-1), 1, MID_GRAY),
        ]))
        story.append(pt)

        # Phone platforms
        possible = phone_result.get("possible", [])
        if possible:
            story.append(Spacer(1, 4*mm))
            story.append(Paragraph("<b>Platforms likely holding your number:</b>", styles["H2"]))
            ph_rows = [["Service", "Status", "Opt-Out URL"]]
            for p in possible:
                ph_rows.append([
                    p.get("service",""),
                    p.get("status",""),
                    Paragraph(
                        f'<link href="{p.get("delete_url","")}">'
                        f'<font color="#6366f1">{p.get("delete_url","")}</font></link>',
                        ParagraphStyle("pu", fontSize=7, fontName="Helvetica",
                                       textColor=colors.HexColor("#6366f1"), leading=10)),
                ])
            pht = Table(ph_rows, colWidths=[55*mm, 25*mm, 82*mm])
            pht.setStyle(TableStyle([
                ("BACKGROUND",    (0,0),(-1,0),  BRAND_BG),
                ("TEXTCOLOR",     (0,0),(-1,0),  WHITE),
                ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
                ("FONTSIZE",      (0,0),(-1,-1), 8),
                ("ROWBACKGROUNDS",(0,1),(-1,-1), [WHITE, LIGHT_GRAY]),
                ("TOPPADDING",    (0,0),(-1,-1), 4),
                ("BOTTOMPADDING", (0,0),(-1,-1), 4),
                ("LEFTPADDING",   (0,0),(-1,-1), 5),
                ("LINEBELOW",     (0,0),(-1,-1), 0.3, MID_GRAY),
                ("VALIGN",        (0,0),(-1,-1), "TOP"),
            ]))
            story.append(pht)

    # ── Action checklist ───────────────────────────────────────────────────────
    story.append(PageBreak())
    _section(story, styles, "✅  Priority Action Checklist")

    # Build unified action list
    all_actions = []
    # Breach actions first
    for b_name in (summary.get("breaches_list") or []):
        all_actions.append({
            "priority": "high",
            "action": f"Change password for services affected by the {b_name} breach",
            "url": "https://haveibeenpwned.com",
            "note": "Use a unique, strong password (≥16 chars). Enable 2FA on all breach-affected services.",
        })

    # Immediate actions from scan
    for act_text in (actions_email if isinstance(actions_email, list) else []):
        if isinstance(act_text, str):
            all_actions.append({"priority":"medium","action":act_text,"url":"","note":""})

    # Phone actions
    if isinstance(actions_phone, list):
        all_actions += actions_phone

    # Easy deletions
    easy = [a for a in found_accts
            if (a.get("delete_difficulty") or "").upper() == "EASY"]
    for e in easy[:5]:
        all_actions.append({
            "priority": "medium",
            "action": f"Delete {e.get('service','')} account (EASY — takes < 2 min)",
            "url": e.get("delete_url",""),
            "note": e.get("delete_guide",""),
        })

    _action_checklist(story, styles, all_actions[:25])

    # ── Legal rights box ───────────────────────────────────────────────────────
    story.append(Spacer(1, 6*mm))
    legal_data = [[
        Paragraph(
            "<b>Your Legal Rights:</b>  Under <b>DPDP Act 2023</b> (India) — right to erasure within <b>90 days</b>. "
            "Under <b>GDPR</b> (EU/UK) — within <b>30 days</b>. "
            "Under <b>CCPA</b> (California) — within <b>45 days</b>.<br/>"
            "Use SanitizeMe's Legal Letters feature to auto-generate jurisdiction-specific erasure requests.",
            ParagraphStyle("lr", fontSize=8.5, fontName="Helvetica",
                           textColor=colors.HexColor("#1e293b"), leading=14)),
    ]]
    lt = Table(legal_data, colWidths=[A4[0] - 40*mm])
    lt.setStyle(TableStyle([
        ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor("#eef2ff")),
        ("TOPPADDING",    (0,0),(-1,-1), 10),
        ("BOTTOMPADDING", (0,0),(-1,-1), 10),
        ("LEFTPADDING",   (0,0),(-1,-1), 12),
        ("RIGHTPADDING",  (0,0),(-1,-1), 12),
        ("BOX",           (0,0),(-1,-1), 1.5, BRAND_ACCENT),
    ]))
    story.append(lt)

    # ── Build ──────────────────────────────────────────────────────────────────
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    buf.seek(0)
    return buf


# ─── FastAPI endpoint ──────────────────────────────────────────────────────────

@router.post("/generate", summary="Generate PDF privacy report")
async def generate_report(req: ReportRequest):
    """
    Accepts the JSON results from email_scan + phone_scan jobs and returns
    a polished PDF report with charts, breach details, and action checklist.
    """
    buf = build_pdf(req)
    filename = f"sanitizeme_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
