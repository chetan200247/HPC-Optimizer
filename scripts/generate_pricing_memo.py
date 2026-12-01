"""Generate the "How Cost Is Included" memo as a PDF (report format)."""
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle)

OUT = Path(__file__).parent.parent / "docs" / "report" / "Pricing_Cost_Model.pdf"
OUT.parent.mkdir(parents=True, exist_ok=True)

NAVY = colors.HexColor("#0B2545"); BLUE = colors.HexColor("#1565C0")
GREY = colors.HexColor("#5B6B7C"); LIGHT = colors.HexColor("#F4F6FB")
GOLD = colors.HexColor("#8C6A1C"); GOLD_BG = colors.HexColor("#F7EFDA")
GREEN = colors.HexColor("#2E7D32"); RED = colors.HexColor("#C62828")

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", fontSize=17, leading=21, textColor=colors.white, fontName="Helvetica-Bold")
H2 = ParagraphStyle("H2", fontSize=11.5, leading=15, textColor=BLUE, fontName="Helvetica-Bold",
                    spaceBefore=10, spaceAfter=3)
H3 = ParagraphStyle("H3", fontSize=10.2, leading=13, textColor=NAVY, fontName="Helvetica-BoldOblique",
                    spaceBefore=6, spaceAfter=3)
BODY = ParagraphStyle("BODY", parent=ss["BodyText"], fontSize=10, leading=14.5, alignment=TA_JUSTIFY,
                      textColor=colors.HexColor("#1A2733"), spaceAfter=6)
BULLET = ParagraphStyle("BULLET", parent=BODY, leftIndent=14, bulletIndent=2, spaceAfter=4)
CAP = ParagraphStyle("CAP", fontSize=8.3, leading=11, textColor=GREY,
                     fontName="Helvetica-Oblique", spaceBefore=2, spaceAfter=10)
FORMULA = ParagraphStyle("FORMULA", fontName="Courier-Bold", fontSize=10.5, leading=15,
                         textColor=NAVY, alignment=TA_CENTER, spaceBefore=6, spaceAfter=4)
FORMULA_KEY = ParagraphStyle("FORMULA_KEY", fontName="Courier", fontSize=8.5, leading=12,
                             textColor=GREY, alignment=TA_CENTER, spaceAfter=8)
CALLOUT_TAG = ParagraphStyle("CALLOUT_TAG", fontSize=8.6, leading=11, textColor=GOLD,
                             fontName="Helvetica-Bold", spaceAfter=3)
CALLOUT_BODY = ParagraphStyle("CALLOUT_BODY", parent=BODY, textColor=colors.HexColor("#3A2F14"),
                              spaceAfter=4)
MONO_SMALL = ParagraphStyle("MONO_SMALL", fontName="Courier", fontSize=8.2, leading=12,
                            textColor=colors.HexColor("#1A2733"))
CELL_PATH = ParagraphStyle("CELL_PATH", fontName="Courier", fontSize=7.6, leading=10.5,
                           textColor=NAVY, wordWrap="CJK")
CELL_TXT = ParagraphStyle("CELL_TXT", fontName="Helvetica", fontSize=8.2, leading=11.5,
                          textColor=colors.HexColor("#1A2733"))
CELL_HEAD = ParagraphStyle("CELL_HEAD", fontName="Helvetica-Bold", fontSize=8.6, leading=11,
                           textColor=colors.white)

story = []

# ---- header band ----
hb = Table([[Paragraph("How Cost Is Included in the Project", H1)]], colWidths=[17*cm])
hb.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,-1), NAVY), ("TOPPADDING", (0,0), (-1,-1), 10),
                        ("BOTTOMPADDING", (0,0), (-1,-1), 10), ("LEFTPADDING", (0,0), (-1,-1), 12)]))
story += [hb]
story.append(Paragraph(
    "Companion memo &middot; electricity pricing, cost&ndash;carbon co-optimisation, and ROI &middot; "
    "IS6611 &middot; Group 11", CAP))
story.append(Spacer(1, 6))


def tbl(data, widths, font=8.6, header_bg=NAVY):
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONTSIZE", (0,0), (-1,-1), font), ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("TEXTCOLOR", (0,0), (-1,-1), colors.HexColor("#1A2733")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING", (0,0), (-1,-1), 5), ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING", (0,0), (-1,-1), 7),
        ("GRID", (0,0), (-1,-1), 0.4, colors.HexColor("#D5DCE6")),
        ("BACKGROUND", (0,0), (-1,0), header_bg), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, LIGHT]),
    ]))
    story.append(t)


def callout(tag, text):
    box = Table([[Paragraph(tag, CALLOUT_TAG)], [Paragraph(text, CALLOUT_BODY)]], colWidths=[17*cm])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), GOLD_BG),
        ("BOX", (0,0), (-1,-1), 0.6, colors.HexColor("#D8C48A")),
        ("TOPPADDING", (0,0), (-1,-1), 8), ("BOTTOMPADDING", (0,0), (-1,-1), 8),
        ("LEFTPADDING", (0,0), (-1,-1), 12), ("RIGHTPADDING", (0,0), (-1,-1), 12),
    ]))
    story.append(box); story.append(Spacer(1, 8))


# ── 1. Why cost at all ─────────────────────────────────────────────────────────
story.append(Paragraph("Why cost at all", H2))
story.append(Paragraph(
    "The project's primary metric is carbon, but an operations manager rarely accepts a scheduling "
    "change on emissions grounds alone &mdash; the electricity bill is the metric they are actually "
    "measured on. The scheduler was therefore extended to treat <b>cost as a first-class objective "
    "alongside carbon</b>, not an afterthought: every recommendation reports both the carbon saved "
    "and the money saved, and the operator sets how the two are balanced. This turns the tool from "
    "a single-purpose carbon utility into a genuine operational decision aid &mdash; and, as the ROI "
    "analysis below shows, the financial case turns out to be the stronger of the two.", BODY))

# ── 2. Where the price comes from ──────────────────────────────────────────────
story.append(Paragraph("Where the price comes from — a representative Time-of-Use tariff", H2))
story.append(Paragraph(
    "TVA is a <b>vertically integrated utility</b>, not a wholesale market &mdash; there is no public "
    "hourly locational price the way there is for carbon intensity via the EIA. Large commercial and "
    "industrial customers on this kind of grid are instead billed on a <b>Time-of-Use (ToU) tariff</b>: "
    "cheap overnight, moderate in the morning/late evening, most expensive on the afternoon/evening "
    "peak, with a higher scale in summer than winter. The project models this with a representative "
    "ToU rate card, centralised in <font face='Courier'>src/models/pricing.py</font>, so it can be "
    "audited and swapped for a real facility contract in one place.", BODY))
story.append(Paragraph("Table 1 — Representative ToU rate card ($/MWh)", H3))
tbl([
    ["Period", "Hours", "Winter (Oct–May)", "Summer (Jun–Sep)"],
    ["Off-peak", "22:00 – 06:00", "$25", "$28"],
    ["Shoulder", "06:00–13:00, 19:00–22:00", "$45", "$52"],
    ["Peak", "13:00 – 19:00", "$75", "$95"],
], [3.4*cm, 6.2*cm, 3.7*cm, 3.7*cm])
story.append(Paragraph("Table 1 — tou_price() rate card by season and hour-of-day period.", CAP))
story.append(Paragraph(
    "Two properties matter for the scheduler. First, the tariff is <b>known with certainty</b> in "
    "advance &mdash; unlike carbon intensity, there is no forecast error on price, so cost savings "
    "are more reliably capturable than carbon savings. Second, off-peak hours are almost always "
    "overnight, which is <i>often</i> but not <i>always</i> the same window that is cleanest.", BODY))

# ── 3. Combining the two objectives ────────────────────────────────────────────
story.append(Paragraph("Combining the two objectives — one blended score, one operator-set weight", H2))
story.append(Paragraph(
    "Carbon intensity (gCO<sub>2</sub>/kWh) and price ($/MWh) live on different scales, so neither can be "
    "compared to the other directly. Both series are first <b>min&ndash;max normalised</b> to [0,1] "
    "across the 48-hour forecast horizon, then blended into a single score the scheduler minimises "
    "when choosing a start window:", BODY))
story.append(Paragraph(
    "score(t) = w &middot; carbon_norm[t .. t+duration] + (1&minus;w) &middot; price_norm[t .. t+duration]",
    FORMULA))
story.append(Paragraph(
    "w = 1 &rarr; pure carbon &nbsp;&nbsp;|&nbsp;&nbsp; w = 0 &rarr; pure cost &nbsp;&nbsp;"
    "|&nbsp;&nbsp; 0 &lt; w &lt; 1 &rarr; balanced &nbsp;&nbsp;|&nbsp;&nbsp; "
    "src/models/optimizer.py, app/main.py", FORMULA_KEY))
story.append(Paragraph(
    "On the live dashboard this weight <i>is</i> the &ldquo;Optimise for &mdash; Carbon / Cost&rdquo; "
    "slider in the Schedule Jobs panel. Moving it re-solves every queued job's recommended start time "
    "in real time, and the panel reports, per job: the recommended start, <b>carbon saved (kg "
    "CO<sub>2</sub>)</b> and <b>cost saved ($)</b> versus running immediately. A price-tier badge "
    "(Low / Mid / High) on the Grid Overview card shows which third of the tariff range the current "
    "hour falls into.", BODY))
callout("THE HONESTY POINT THIS FEATURE DEPENDS ON",
        "<b>Carbon-optimal is not the same as cost-optimal.</b> Clean hours are set by the generation "
        "mix; cheap hours are set by demand. They overlap often &mdash; overnight tends to be both "
        "cleaner and cheaper &mdash; but not always. Chasing the single cleanest hour can push a job "
        "into an expensive on-peak slot. The slider exists specifically to make this tension visible "
        "and let the operator choose, rather than have the tool silently pick one at the expense of "
        "the other.")

# ── 4. What it is worth ────────────────────────────────────────────────────────
story.append(Paragraph("What it is worth — cost–carbon trade-off and ROI", H2))
story.append(Paragraph(
    "To quantify the financial dimension, the load-shifting optimiser was swept across the full "
    "carbon-versus-cost weighting, recording the annual carbon saved and annual electricity cost "
    "saved at each setting &mdash; tracing a Pareto frontier. Carbon is monetised at roughly "
    "$85/tCO<sub>2</sub> (EU ETS level) to express a combined annual benefit.", BODY))
story.append(Paragraph("Table 2 — Cost–carbon Pareto sweep", H3))
tbl([
    ["Weight setting", "Carbon saved (t/yr)", "Electricity saved ($/yr)", "Total benefit ($/yr)"],
    ["Pure cost (w = 0)", "23.9", "$71,710", "$73,742"],
    ["Balanced (w = 0.5)", "57.7", "$64,008", "$68,917"],
    ["Pure carbon (w = 1)", "87.5", "−$4,837", "$2,597"],
], [4.3*cm, 4.2*cm, 4.4*cm, 4.1*cm])
story.append(Paragraph(
    "Table 2 — data/processed/cost_carbon_tradeoff.csv; carbon monetised at ~$85/tCO<sub>2</sub>.", CAP))

story.append(Paragraph("Three findings", H3))
for it in [
    "<b>The electricity bill dwarfs the monetised carbon.</b> Cost savings run up to ~$72,000/yr "
    "against roughly $2,000&ndash;7,400/yr of monetised carbon &mdash; a factor of ten to "
    "twenty-five. The financial case rests on the bill; carbon reduction is a valuable co-benefit "
    "riding along with it.",
    "<b>There is a &ldquo;free-carbon&rdquo; region.</b> At low carbon weight, the full cost saving "
    "is captured <i>together with</i> roughly 45 tCO<sub>2</sub>/yr, because cheap off-peak hours are "
    "often also the cleaner ones &mdash; no trade-off required to get both.",
    "<b>Chasing maximum carbon can lose money.</b> The pure-carbon setting gives up about $4,800/yr "
    "on the bill (a negative cost line) by pushing jobs into expensive on-peak hours in search of "
    "the single cleanest window &mdash; exactly the tension the slider is built to expose rather "
    "than hide.",
]:
    story.append(Paragraph(it, BULLET, bulletText="—"))
story.append(Spacer(1, 4))
story.append(Paragraph(
    "Because the intervention is a software change with essentially no implementation cost, an "
    "annual benefit in the tens of thousands of dollars implies near-immediate payback: this is a "
    "<b>negative-cost abatement measure</b> &mdash; it reduces emissions while the facility is paid "
    "to do so, across most of the weight range.", BODY))

# ── 5. Scope of the claim ──────────────────────────────────────────────────────
story.append(Paragraph("Scope of the claim — what this figure is, and is not", H2))
for it in [
    "The ToU rates are a <b>model</b> representative of typical US commercial/industrial tariffs "
    "&mdash; not TVA's actual contract with ORNL. A real deployment would substitute the facility's "
    "own rate schedule; the dollar <i>magnitudes</i> here are illustrative, but the <i>shape</i> of "
    "the trade-off (cost dominates, a free-carbon region exists, pure-carbon can cost money) is "
    "structural and would hold under a different rate card.",
    "The $85/tCO<sub>2</sub> carbon price used to build the combined &ldquo;total benefit&rdquo; column "
    "is one plausible reference point (EU ETS), not a value TVA or ORNL are bound by &mdash; it "
    "exists only to make carbon and cost comparable in a single number for this analysis, and is "
    "separate from the operational scheduler, which never needs to monetise carbon to make a "
    "decision.",
]:
    story.append(Paragraph(it, BULLET, bulletText="•"))
story.append(Spacer(1, 4))

# ── 6. Where this lives in the codebase ────────────────────────────────────────
story.append(Paragraph("Reference — where this lives in the codebase", H2))
_filemap = [
    ("src/models/pricing.py", "tou_price(), price_series() — the representative ToU rate card and "
     "season/hour-to-tier logic."),
    ("src/models/optimizer.py", "joint_greedy_schedule() — the offline reference implementation of "
     "the blended carbon/cost scoring function."),
    ("app/main.py", "joint_schedule(), schedule_queue() — the live-dashboard scheduler; reads the "
     "slider weight and reports per-job carbon &amp; cost saved."),
    ("app/data/forecast_window.csv", "The price column consumed by the dashboard alongside ci for "
     "the 48-hour window."),
    ("data/processed/cost_carbon_tradeoff.csv", "The swept Pareto results (weight &rarr; annual "
     "tCO<sub>2</sub> &rarr; annual $) behind Table 2."),
]
_filemap_data = [[Paragraph("File", CELL_HEAD), Paragraph("Purpose", CELL_HEAD)]]
for path, desc in _filemap:
    _filemap_data.append([Paragraph(path, CELL_PATH), Paragraph(desc, CELL_TXT)])
fm = Table(_filemap_data, colWidths=[5.2*cm, 11.8*cm], repeatRows=1)
fm.setStyle(TableStyle([
    ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
    ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6),
    ("LEFTPADDING", (0,0), (-1,-1), 7), ("RIGHTPADDING", (0,0), (-1,-1), 7),
    ("GRID", (0,0), (-1,-1), 0.4, colors.HexColor("#D5DCE6")),
    ("BACKGROUND", (0,0), (-1,0), NAVY),
    ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, LIGHT]),
]))
story.append(fm)

story.append(Spacer(1, 10))
story.append(Paragraph(
    "Carbon-Aware Scheduling for Data Centres &middot; Group 11 &middot; Companion to Section 12, "
    "Cost&ndash;Carbon Trade-off and ROI", CAP))

SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2*cm, rightMargin=2*cm,
                  topMargin=1.6*cm, bottomMargin=1.6*cm).build(story)
print("PDF written →", OUT, f"({OUT.stat().st_size//1024} KB)")
