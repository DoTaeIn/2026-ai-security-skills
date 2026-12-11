"""Build the English, five-minute lecture deck from checked experiment evidence."""

import argparse
import csv
import json
import math
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
WIDTH, HEIGHT = 1280, 720
MARGIN = 74
RIGHT = WIDTH - MARGIN
REGULAR, BOLD = "Refinery-Regular", "Refinery-Bold"


def register_fonts():
    for regular, bold in (
        ("/System/Library/Fonts/Supplemental/Arial.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ):
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont(REGULAR, regular))
            pdfmetrics.registerFont(TTFont(BOLD, bold))
            return
    raise FileNotFoundError("Install Arial or Liberation Sans to render the presentation.")


PAPER = HexColor("#F7F6F1")
WHITE = HexColor("#FFFFFF")
INK = HexColor("#142E2D")
MUTED = HexColor("#42605E")
RULE = HexColor("#C6D4CF")
SOFT = HexColor("#E8EEE8")
TEAL = HexColor("#00776E")
DARK = HexColor("#112C2A")
DARK_GRID = HexColor("#2C504D")
LIGHT = HexColor("#D2E4DA")
MINT = HexColor("#AAE7C3")
ORANGE = HexColor("#F3B478")
AMBER = HexColor("#89501E")

REPO_ROOT = "https://github.com/DoTaeIn/2026-ai-security-skills"
REPO_BRANCH = "codex/refinery-watch-final"
REPO = f"{REPO_ROOT}/tree/{REPO_BRANCH}/RefineryWatch"
ZIP = f"{REPO_ROOT}/archive/refs/heads/{REPO_BRANCH}.zip"
UNB = "https://www.unb.ca/cic/datasets/iiot-dataset-2025.html"
KAGGLE = "https://www.kaggle.com/datasets/muhammadirfangull/cic-iiot-2025"
HSE = "https://www.hse.gov.uk/pubns/chis6.pdf"
SANS = "https://www.sans.org/blog/the-2024-state-of-ics-ot-cybersecurity-our-past-and-our-future"
VANTAGE = "https://www.nozominetworks.com/platform/vantage"
NIST = "https://csrc.nist.gov/pubs/sp/800/82/r3/final"
DEMO_PATH = PROJECT / "demo" / "index.html"
SCREENSHOT = DEMO_PATH.with_name("console.png")
RESULTS = PROJECT / "experiment" / "results"
DEMO_NOTES = HERE / "demo_notes.json"
OUTPUT = HERE / "RefineryWatch.pdf"


def fmt_pct(value: float, precision=1) -> str:
    return f"{100 * value:.{precision}f}%"


def plot_color(selected: bool):
    return TEAL if selected else MUTED


class Deck:
    def __init__(self, output):
        self.c = Canvas(output, pagesize=(WIDTH, HEIGHT), pageCompression=1, invariant=1, pdfVersion=(1, 7))
        self.c.setTitle("RefineryWatch | A read-only refinery OT review console")
        self.c.setAuthor("DataSense | Team 5")
        self.c.setSubject("Final presentation | AI and Security Technology")
        self.page = 0

    def text(self, x, y, value, size=24, color=INK, bold=False, align="left"):
        font = BOLD if bold else REGULAR
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        text_y = HEIGHT - y
        if align == "center":
            self.c.drawCentredString(x, text_y, value)
        elif align == "right":
            self.c.drawRightString(x, text_y, value)
        else:
            self.c.drawString(x, text_y, value)
        return self.c.stringWidth(value, font, size)

    def para(self, x, y, value, width, size=24, gap=None, color=INK, bold=False):
        font = BOLD if bold else REGULAR
        step = gap or size * 1.22
        for section in value.split("\n"):
            words = section.split()
            line = ""
            for word in words:
                expanded = f"{line} {word}".strip()
                if line and self.c.stringWidth(expanded, font, size) > width:
                    self.text(x, y, line, size, color, bold)
                    y += step
                    line = word
                else:
                    line = expanded
            self.text(x, y, line, size, color, bold)
            y += step
        return y

    def link(self, x, y, value, url, size=20, color=TEAL, bold=True):
        w = self.text(x, y, value, size, color, bold)
        self.line(x, y + 4, x + w, y + 4, color, 0.7)
        self.c.linkURL(url, (x, HEIGHT - y - 5, x + w, HEIGHT - y + size), relative=0)
        return w

    def rect(self, x, y, width, height, fill=None, stroke=None, radius=0):
        if fill is not None:
            self.c.setFillColor(fill)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
        self.c.setLineWidth(1)
        if radius:
            self.c.roundRect(x, HEIGHT - y - height, width, height, radius, stroke=bool(stroke), fill=bool(fill))
        else:
            self.c.rect(x, HEIGHT - y - height, width, height, stroke=bool(stroke), fill=bool(fill))

    def line(self, x1, y1, x2, y2, color=RULE, thickness=1, dash=None):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(thickness)
        self.c.setDash(dash or [])
        self.c.line(x1, HEIGHT - y1, x2, HEIGHT - y2)
        self.c.setDash([])

    def path(self, points, stroke, thickness=2, arrow=False, dash=None):
        for (x1, y1), (x2, y2) in zip(points[:-1], points[1:]):
            self.line(x1, y1, x2, y2, stroke, thickness, dash)
        if arrow:
            x1, y1 = points[-2]
            x2, y2 = points[-1]
            direction = math.atan2(y2 - y1, x2 - x1)
            for delta in (-0.58, 0.58):
                self.line(x2, y2, x2 - 9 * math.cos(direction + delta), y2 - 9 * math.sin(direction + delta), stroke, thickness)

    def dot(self, x, y, radius, color, stroke=None, stroke_width=1.5):
        self.c.setFillColor(color)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
            self.c.setLineWidth(stroke_width)
        self.c.circle(x, HEIGHT - y, radius, stroke=bool(stroke), fill=1)

    def start(self, dark=False, label=None):
        self.page += 1
        self.rect(0, 0, WIDTH, HEIGHT, DARK if dark else PAPER)
        if label:
            self.text(MARGIN, 49, label.upper(), 16, MINT if dark else TEAL, True)

    def header(self, title, subtitle, dark=False):
        self.text(MARGIN, 109, title, 47, WHITE if dark else INK, True)
        self.para(MARGIN, 153, subtitle, 1100, 23, color=LIGHT if dark else MUTED)

    def finish(self, dark=False, sources=()):
        footer_color = LIGHT if dark else MUTED
        self.line(MARGIN, 663, RIGHT, 663, DARK_GRID if dark else RULE)
        x = MARGIN
        if not sources:
            self.text(x, 692, "REFINERYWATCH   /   TEAM 5", 13, footer_color, True)
        for index, source in enumerate(sources):
            if index:
                x += self.text(x, 692, "  /  ", 13, footer_color)
            if isinstance(source, tuple):
                caption, url = source
                x += self.link(x, 692, caption, url, 13, MINT if dark else TEAL, False)
            else:
                x += self.text(x, 692, source, 13, footer_color)
        self.text(RIGHT, 692, f"{self.page:02d}", 13, footer_color, True, "right")
        self.c.showPage()

    def photo(self, source, x, y, width, height):
        with Image.open(source) as original:
            aspect = original.width / original.height
            render_width = min(width, height * aspect)
            render_height = render_width / aspect
            image = ImageReader(original.convert("RGB"))
            self.c.drawImage(image, x, HEIGHT - y - render_height, render_width, render_height)
        return render_width, render_height


def cover(deck):
    deck.start(dark=True)
    deck.text(MARGIN, 83, "DATASENSE  /  TEAM 5", 17, MINT, True)
    deck.text(MARGIN, 305, "RefineryWatch", 110, WHITE, True)
    deck.text(MARGIN + 4, 373, "A read-only review console for refinery OT", 34, LIGHT)
    deck.text(MARGIN + 4, 494, "When a network alert arrives,", 25, MINT, True)
    deck.text(MARGIN + 4, 527, "which equipment should the control room check first?", 25, WHITE)
    deck.line(951, 167, 951, 527, DARK_GRID, 2)
    deck.text(982, 204, "MILFORD HAVEN", 14, ORANGE, True)
    deck.text(982, 303, "275", 90, WHITE, True)
    deck.para(985, 343, "Process alarms in the 11 minutes before the explosion", 216, 19, 25, LIGHT)
    deck.text(985, 431, "Historical incident, 1994", 14, LIGHT)
    deck.finish(dark=True, sources=(("UK Health and Safety Executive, Better alarm handling", HSE),))


def features(deck):
    deck.start(label="Data-driven analysis")
    deck.header("Packet count and TTL led our 1-second tree",
                "Midterm feature importance shows what shaped the decision tree’s splits.")
    plot_left = 361
    plot_top = 245
    plot_width = 375
    chart_bottom = 524
    deck.text(MARGIN, 219, "Normalized decision-tree impurity importance", 17, MUTED, True)
    labels_and_values = [
        ("Total packet count", 0.34442326947027746),
        ("Minimum time to live (TTL)", 0.17917168045110543),
        ("Source MAC count", 0.06821017842305988),
        ("Destination packet count", 0.06513020191416692),
    ]
    for tick in range(5):
        x = plot_left + tick / 4 * plot_width
        deck.line(x, plot_top, x, chart_bottom, RULE)
        deck.text(x, chart_bottom + 24, f"{tick * 0.1:.1f}", 15, MUTED, align="center")
    for index, (label, value) in enumerate(labels_and_values):
        y = 270 + index * 64
        deck.text(plot_left - 18, y + 12, label, 19, INK, align="right")
        w = value / 0.40 * plot_width
        deck.rect(plot_left, y - 8, w, 27, TEAL if index < 2 else HexColor("#7C9691"))
        deck.text(plot_left + w + 12, y + 12, f"{value:.3f}", 18, INK, True)
    deck.line(807, 228, 807, 551)
    deck.text(843, 245, "What an operator can check", 25, INK, True)
    deck.para(843, 289, "Put packet volume beside the alert time and equipment. Compare it with historian or maintenance records.",
              333, 23, color=INK)
    deck.para(843, 439, "The final models retain packet counts. TTL is a midterm finding.",
              333, 22, color=MUTED)
    deck.text(MARGIN, 611, "CIC IIoT 2025 team export   /   685,671 pre-aggregated rows   /   71 numeric features",
              20, TEAL, True)
    deck.finish(sources=("Team 5 midterm, feature_importance_top10.csv (1 s decision tree)",
                         "Course lectures 7–10",
                         ("CIC IIoT 2025", UNB)))


def node(deck, center_x, center_y, title, sub, width, fill=SOFT, stroke=RULE, text_color=INK):
    deck.rect(center_x - width / 2, center_y - 38, width, 76, fill, stroke, radius=8)
    deck.text(center_x, center_y - 2, title, 23, text_color, True, "center")
    deck.text(center_x, center_y + 24, sub, 17, text_color, align="center")


def pipeline(deck, locked):
    deck.start(label="Security technology")
    deck.header("The binary gate routes each window",
                "Twenty decision trees score 1–10 s traffic windows. Each duration has its own binary and 8-class models.")
    node(deck, 289, 222, "Traffic window", "Pre-aggregated features", 255)
    node(deck, 658, 222, "Binary model", "Attack score p", 245)
    deck.path([(417, 222), (535, 222)], MUTED, arrow=True)
    deck.path([(658, 260), (658, 294), (205, 294), (205, 329)], MUTED, arrow=True)
    deck.path([(658, 260), (658, 329)], MUTED, arrow=True)
    deck.path([(658, 260), (658, 294), (1070, 294), (1070, 329)], MUTED, arrow=True)
    low, high = locked["selected"]["low"], locked["selected"]["atk"]
    node(deck, 205, 367, "Low score", f"p < {low:.3f}", 238)
    node(deck, 658, 367, "Borderline score", f"{low:.3f} ≤ p < {high:.2f}", 310)
    node(deck, 1070, 367, "High score", f"p ≥ {high:.2f}", 248)
    for x in (205, 658, 1070):
        deck.path([(x, 405), (x, 446)], MUTED, arrow=True)
    node(deck, 205, 484, "NORMAL", "Keep in monitoring log", 238, SOFT)
    node(deck, 658, 484, "8-class recheck", "BENIGN + seven attack types", 310, HexColor("#F4E7DA"), HexColor("#DEC5AB"))
    node(deck, 1070, 484, "ATTACK", "Call 8-class model for type", 248, HexColor("#DCECE2"))
    deck.path([(658, 522), (658, 549)], MUTED, arrow=True)
    deck.text(658, 578, "NORMAL  /  CAUTION  /  ATTACK", 22, AMBER, True, "center")
    deck.text(MARGIN, 626, "CAUTION queues a simulated hold. ATTACK displays a simulated block and an urgent alert.", 21, TEAL, True)
    deck.finish(sources=("Team design memo, binary_gate&multi_confirm.md",
                         ("RefineryWatch implementation", REPO),
                         ("NIST SP 800-82 Rev. 3", NIST)))


def validation(deck, locked, candidates):
    selection = locked["selection"]
    example = selection["validation_example"]
    selected = selection["validation_selected"]
    deck.start(label="Validation-only policy search")
    deck.header("We tested both cutoffs on validation data",
                f"{selection['evaluated']:,} cutoff pairs tested. {selection['feasible']:,} passed all three detection constraints.")
    left, right, top, bottom = 135, 707, 234, 532
    xmax = 4000
    y_step = 600
    ymax = y_step * math.ceil(max(int(row["attack_normal"]) for row in candidates) / y_step)

    def xy(benign_attack, attack_normal):
        return (left + (right - left) * benign_attack / xmax,
                bottom - (bottom - top) * attack_normal / ymax)

    deck.text(MARGIN, 211, "Attack windows missed", 18, INK, True)
    for yy in range(0, ymax + 1, y_step):
        _, y = xy(0, yy)
        deck.line(left, y, right, y)
        deck.text(left - 13, y + 5, f"{yy:,}", 15, MUTED, align="right")
    for xx in range(0, xmax + 1, 1000):
        x, _ = xy(xx, 0)
        deck.line(x, top, x, bottom)
        deck.text(x, bottom + 23, f"{xx:,}", 15, MUTED, align="center")

    for passing in (False, True):
        hue = Color(0.40, 0.45, 0.43, alpha=0.22) if not passing else Color(0.00, 0.47, 0.43, alpha=0.28)
        marks = {(int(row["benign_attack"]), int(row["attack_normal"])) for row in candidates
                 if (row["feasible"] == "True") == passing and int(row["benign_attack"]) <= xmax}
        for x, y in marks:
            deck.dot(*xy(x, y), 2.6, hue)
    _, cap_y = xy(0, example["attack_normal"])
    deck.line(left, cap_y, right, cap_y, AMBER, 1.3, [5, 4])
    deck.text(right - 9, cap_y - 8, "Example’s miss count", 14, AMBER, True, "right")
    for name, row, chosen in (("E", example, False), ("T", selected, True)):
        x, y = xy(row["benign_attack"], row["attack_normal"])
        hue = plot_color(chosen)
        deck.dot(x, y, 13, hue, PAPER, 2)
        deck.text(x, y + 6, name, 16, WHITE, True, "center")
    deck.text((left + right) / 2, 583, "Benign windows flagged ATTACK", 18, INK, True, "center")
    outside = sum(int(row["benign_attack"]) > xmax for row in candidates)
    deck.text(MARGIN, 632, f"{outside} pairs above {xmax:,} false urgent alerts sit outside the view.", 15, MUTED)
    deck.dot(519, 627, 5, TEAL)
    deck.text(531, 632, "Passed", 15, MUTED)
    deck.dot(609, 627, 5, HexColor("#9CA9A2"))
    deck.text(621, 632, "Failed", 15, MUTED)

    deck.line(756, 205, 756, 620)
    deck.text(791, 227, "Selection rule", 24, INK, True)
    deck.para(791, 266, "Keep attack-window misses, missed captures, and captures without an urgent verdict at or below the example.",
              390, 19, 25, MUTED)
    deck.para(791, 366, "Then minimize weighted cost across misses, false urgent alerts, and review decisions.",
              390, 19, 25, MUTED)
    for index, (marker, name, limits, stats, chosen) in enumerate((
        ("E", "Example", locked["example"], example, False),
        ("T", "Tuned", locked["selected"], selected, True),
    )):
        y = 482 + 66 * index
        hue = plot_color(chosen)
        deck.dot(802, y - 6, 11.5, hue)
        deck.text(802, y - 1, marker, 15, WHITE, True, "center")
        deck.text(822, y, f"{name}    {limits['low']:g} / {limits['atk']:.2f}", 19, hue, True)
        deck.text(822, y + 25,
                  f"{stats['attack_normal']:,} missed · {stats['benign_attack']:,} false urgent · {stats['loss']:,} cost",
                  15, MUTED)
    deck.finish(sources=(("Validation grid and locked policy", f"{REPO}/experiment/results"),
                         "Counts per window",
                         "Course lecture 9, quantitative position"))


def heldout(deck, test, short_review_share):
    previous = test["example"]
    current = test["selected"]
    example, selected = previous["windows"], current["windows"]
    reduction = 1 - selected["benign_urgent"] / example["benign_urgent"]
    deck.start(label="Held-out replay")
    deck.header(f"False urgent alerts fell {fmt_pct(reduction, 0)}",
                f"The tuned rule still sent more benign windows to CAUTION. Test set: {selected['rows']:,} windows.")
    left, axis_width = 345, 505
    maximum = 0.35
    deck.text(MARGIN, 219, f"Share of {selected['benign_rows']:,} benign windows", 19, INK, True)
    for percentage in range(0, 36, 5):
        x = left + axis_width * percentage / 35
        deck.line(x, 238, x, 508, RULE)
        deck.text(x, 533, f"{percentage}%", 15, MUTED, align="center")

    for index, (label, metric) in enumerate((
        ("False urgent alerts", "benign_urgent_rate"),
        ("Sent to review", "benign_caution_rate"),
    )):
        y = 281 + index * 127
        deck.text(MARGIN, y + 19, label, 21, INK, True)
        for offset, value, name, is_selected in ((0, example[metric], "Example", False),
                                                  (38, selected[metric], "Tuned", True)):
            hue = plot_color(is_selected)
            deck.text(left - 14, y + offset + 5, name, 16, hue, is_selected, "right")
            bar = axis_width * value / maximum
            deck.rect(left, y + offset - 13, bar, 22, hue if is_selected else HexColor("#8CA39A"))
            deck.text(left + bar + 10, y + offset + 5, fmt_pct(value, 2), 17, INK, True)
    deck.text(MARGIN, 608,
              f"{fmt_pct(short_review_share)} of benign review windows were 1 or 2 seconds long.",
              20, TEAL, True)

    deck.line(912, 214, 912, 613)
    deck.text(943, 279, fmt_pct(selected["attack_flagged_recall"], 2), 45, TEAL, True)
    deck.para(943, 311, f"of attack windows flagged by the tuned rule, versus {fmt_pct(example['attack_flagged_recall'], 2)}.",
              246, 20, 25, INK)
    deck.para(943, 426,
              f"{current['merged']['benign_flagged_merged']:,} merged benign flag intervals under each rule. "
              f"The tuned rule still missed {selected['missed']:,} attack windows.",
              246, 19, 24, AMBER, True)
    deck.finish(sources=(("Held-out metrics", f"{REPO}/experiment/results"),
                         "CAUTION or ATTACK counts as flagged",
                         "Course lectures 9–10, shared scale and direct labels"))


def demo(deck, values, source, draft=False):
    deck.start(dark=True, label="Replay demonstration")
    deck.header("The operator sees where to investigate",
                "A simplified CDU 1 map links network verdicts to the equipment and time an operator can check.", True)
    x, top, w, h = MARGIN, 203, 762, 429
    if source.is_file():
        ww, hh = deck.photo(source, x, top, w, h)
        deck.rect(x, top, ww, hh, stroke=DARK_GRID)
    elif draft:
        deck.rect(x, top, w, h, fill=DARK_GRID)
        deck.text(x + w / 2, top + h / 2, "Draft replay frame", 25, LIGHT, align="center")
    else:
        raise FileNotFoundError(source)
    side = 861
    deck.text(side, 228, values["case"], 20, MINT, True)
    deck.para(side, 270, values["finding"], 331, 23, 28, WHITE, True)
    deck.para(side, 379, values["handoff"], 331, 20, 25, LIGHT)
    deck.text(side, 497, "Open this PDF in Adobe Reader.", 17, MINT, True)
    deck.para(side, 525, "Open Attachments, save the demo ZIP, then unzip it and open index.html.",
              329, 17, 22, LIGHT)
    deck.link(side, 588, "Team repository ZIP", ZIP, 17, color=MINT)
    deck.para(side, 612, "With team access, open RefineryWatch/demo/index.html from the unzipped repository.",
              329, 14, 18, LIGHT)
    deck.finish(dark=True, sources=("Project replay screenshot",
                                    "Fictional refinery map adapted from the refinery brief",
                                    ("Demo source", f"{REPO}/demo")))


def impact(deck):
    deck.start(label="Potential social impact")
    deck.header("Give OT and operations the same evidence",
                "A handoff records the equipment, time, verdict, and evidence for the operator’s next check.")
    # Large survey number and two aligned evidence paragraphs are legible on a projector.
    deck.text(MARGIN, 281, "31%", 105, TEAL, True)
    deck.para(MARGIN + 1, 322, "of respondents reported a security operations center with ICS/OT capabilities.",
              346, 24, 29)
    deck.link(MARGIN, 434, "SANS 2024 ICS/OT survey", SANS, 18)
    deck.line(453, 214, 453, 563)
    deck.text(491, 241, "Market evidence", 26, INK, True)
    deck.para(491, 282, "Nozomi Vantage organizes risk by zone and site and correlates and prioritizes alerts.",
              649, 23, 28, MUTED)
    deck.text(491, 394, "What a pilot would measure", 26, INK, True)
    deck.para(491, 434, "Compare this console with an alert table. Measure handoff accuracy, time to identify the zone, and reviews per shift.",
              650, 23, 28, MUTED)
    deck.para(MARGIN, 606,
              "Earlier investigation could help protect workers and nearby communities while operators retain control.",
              1110, 22, 26, TEAL, True)
    deck.finish(sources=(("SANS 2024 survey", SANS), ("Nozomi Vantage product documentation", VANTAGE),
                         ("NIST OT safety and reliability guidance", NIST),
                         "Operator study pending"))


def layout_appendix(deck):
    deck.start(label="Appendix / Refinery mapping")
    deck.header("From crude receipt to product shipping",
                "The demo maps dataset devices to a fictional CDU 1 process based on the supplied refinery brief.")
    zone_specs = [
        ("Crude storage", "and transfer", "Tanks · transfer pumps", "PLC · tank gauges"),
        ("Preheat and", "desalting", "Heat exchange · desalter", "DCS · package PLC"),
        ("Fired", "heater", "Furnace · burners", "DCS · burner management"),
        ("Atmospheric", "distillation", "Column · side strippers", "DCS · field instruments"),
        ("Product storage", "and shipping", "Product tanks · transfer", "PLC · tank gauges"),
    ]
    deck.rect(291, 217, 694, 232, fill=HexColor("#E1EBE4"), stroke=HexColor("#90AEA4"), radius=9)
    deck.text(312, 242, "CDU 1 diagnostic scope", 18, TEAL, True)
    for i, (one, two, equip, controls) in enumerate(zone_specs):
        x = MARGIN + i * 232
        if i < len(zone_specs) - 1:
            deck.path([(x + 196, 337), (x + 232, 337)], AMBER, arrow=True)
        deck.rect(x, 263, 197, 151, WHITE, RULE, radius=7)
        deck.text(x + 15, 297, one, 21, INK, True)
        deck.text(x + 15, 321, two, 21, INK, True)
        deck.text(x + 15, 358, equip, 14, MUTED)
        deck.text(x + 15, 387, controls, 14, MUTED)
    for x, title, content in [
        (75, "Control room / OT systems", "HMI · DCS server · engineering station · historian"),
        (662, "Independent safety systems", "Safety instrumented systems · emergency shutdown · fire & gas"),
    ]:
        deck.text(x, 508, title, 24, INK, True)
        deck.para(x, 543, content, 495, 19, 25, MUTED)
    deck.text(MARGIN, 625, "Orange connectors show material flow. The replay uses copied network features.", 18, AMBER, True)
    deck.finish(sources=("Supplied refinery brief, slides 1–3, process layout and OT asset table",
                         ("RefineryWatch mapping and demo", f"{REPO}/demo")))


def methods_appendix(deck, summary, audit):
    deck.start(label="Appendix / Evidence and reproducibility")
    deck.header("How we evaluated the benchmark replay",
                "The benchmark provides labeled traffic windows. Field performance and safety outcomes require a pilot.")
    locked = summary["policies"]["selection"]["loss_weights"]
    test = summary["test"]["selected"]
    notes = (
        ("Data partitioning", "We split inferred attack captures chronologically within type, grouping near-time source labels. "
         "The normal data came from one recording, split across 12-minute blocks with 10-second boundary guards."),
        ("Training and evaluation", f"{len(audit['feature_columns'])} network features. Train / validation / test windows "
         f"{audit['rows_by_partition']['train']:,} / {audit['rows_by_partition']['validation']:,} / "
         f"{audit['rows_by_partition']['test']:,}. Attack captures are inferred from the supplied metadata."),
        ("Validation loss weights",
         f"{locked['attack_normal']} for a missed attack, {locked['attack_caution']} for attack CAUTION, "
         f"{locked['benign_attack']} for a false urgent alert, and {locked['benign_caution']} for benign CAUTION. "
         "These are design weights for the replay."),
        ("Replay limits",
         f"All {test['captures']['attack_records']} inferred attack captures had an urgent verdict under both rules. "
         "Overlapping windows and the single benign recording limit how far these rates generalize."),
    )
    for index, (heading, copy) in enumerate(notes):
        y = 218 + index * 101
        deck.text(MARGIN, y, heading, 20, INK, True)
        deck.para(MARGIN, y + 28, copy, 657, 18, 22, MUTED)
    deck.line(782, 211, 782, 620)
    deck.text(820, 220, "Code, outputs, and data", 24, INK, True)
    deck.link(820, 262, "RefineryWatch team GitHub branch", REPO, 18)
    deck.link(820, 296, "Official CIC IIoT 2025 dataset", UNB, 18)
    deck.link(820, 330, "Project’s aggregated data source", KAGGLE, 18)
    deck.para(820, 377, "Team GitHub access is required. The repository README gives the dataset filename, checksum, and reproduction commands.",
              356, 19, 25, MUTED)
    deck.text(820, 508, "Borderline recheck", 20, INK, True)
    deck.para(820, 537, "Clear when BENIGN ≥ 0.60. Escalate when the top attack score ≥ 0.65 and BENIGN < 0.30. "
              "Send the other cases to CAUTION. These scores are uncalibrated.",
              356, 18, 22, MUTED)
    deck.finish(sources=(("RefineryWatch README", REPO),
                         "Course lectures 7–11",
                         ("Canadian Institute for Cybersecurity", UNB)))


def comparison_appendix(deck, test, policy):
    deck.start(label="Appendix / All held-out baselines")
    deck.header("The gate changes the kind of work operators see",
                "Same test split for every rule. Benign intervals merge overlapping or touching windows by device and capture.")
    x = [MARGIN + 15, 421, 615, 804, 986, RIGHT - 16]
    columns = ("Policy", "Attack windows", "False urgent", "Benign CAUTION", "Merged urgent", "8-class calls")
    second = ("", "missed", "windows", "windows", "benign intervals", "")
    deck.rect(MARGIN, 213, RIGHT - MARGIN, 65, DARK)
    for i, (name, sub) in enumerate(zip(columns, second)):
        align = "left" if i == 0 else "right"
        deck.text(x[i], 239, name, 17, WHITE, True, align)
        deck.text(x[i], 262, sub, 15, LIGHT, False, align)

    tuned = policy["selected"]
    for index, (key, name) in enumerate((
        ("binary_050", "Binary only 0.50"),
        ("binary_038", "Binary only 0.38"),
        ("multi", "8-class only"),
        ("example", "Example gate (0.15 / 0.38)"),
        ("selected", f"Tuned gate ({tuned['low']:g} / {tuned['atk']:.2f})"),
    )):
        method = test[key]
        row = method["windows"]
        values = (
            name,
            f"{row['missed']:,}",
            f"{row['benign_urgent']:,}",
            f"{row['benign_caution']:,}",
            f"{method['merged']['benign_urgent_merged']:,}",
            fmt_pct(row["multi_call_rate"]),
        )
        is_selected = key == "selected"
        y = 278 + 54 * index
        if index % 2 == 0:
            deck.rect(MARGIN, y, RIGHT - MARGIN, 54, SOFT)
        if is_selected:
            deck.rect(MARGIN, y, 4, 54, TEAL)
        for i, value in enumerate(values):
            deck.text(x[i], y + 34, value, 19, TEAL if is_selected else INK, is_selected,
                      "left" if i == 0 else "right")
    selected = test["selected"]["windows"]
    deck.para(MARGIN, 589,
              f"Type labels matched in {selected['attack_type_exact']:,} of {selected['attack_type_named']:,} true attack windows "
              f"where the tuned gate displayed a type ({fmt_pct(selected['attack_type_precision_of_named'])}).",
              1090, 20, 26, MUTED)
    deck.finish(sources=(("Held-out summary and per-width metrics", f"{REPO}/experiment/results"),
                         "Dataset benchmark replay on pre-aggregated windows"))


def json_data(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def embed_demo(pdf_data, output, demo_path):
    zipped = BytesIO()
    with ZipFile(zipped, "w") as archive:
        archive.writestr(ZipInfo("index.html"), demo_path.read_bytes(), compress_type=ZIP_DEFLATED)

    writer = PdfWriter(clone_from=PdfReader(pdf_data), keep_initial_header=True)
    embedded = writer.add_attachment("RefineryWatch-demo.zip", zipped.getvalue())
    embedded.subtype = NameObject("/application/zip")
    writer.write(output)


def build(output, results, demo_notes, screenshot, demo_path, draft):
    register_fonts()
    summary = json_data(results / "summary.json")
    audit = json_data(results / "source_audit.json")
    with (results / "validation_grid.csv").open(newline="", encoding="utf-8") as file:
        candidates = list(csv.DictReader(file))
    with (results / "test_by_k.csv").open(newline="", encoding="utf-8") as file:
        short_reviews = sum(int(row["benign_caution"]) for row in csv.DictReader(file)
                            if row["policy"] == "selected" and int(row["k"]) in (1, 2))
    short_review_share = short_reviews / summary["test"]["selected"]["windows"]["benign_caution"]
    content = BytesIO()
    deck = Deck(content)
    cover(deck)
    features(deck)
    pipeline(deck, summary["policies"])
    validation(deck, summary["policies"], candidates)
    heldout(deck, summary["test"], short_review_share)
    demo(deck, json_data(demo_notes), screenshot, draft)
    impact(deck)
    layout_appendix(deck)
    methods_appendix(deck, summary, audit)
    comparison_appendix(deck, summary["test"], summary["policies"])
    deck.c.save()
    content.seek(0)
    if draft:
        output.write_bytes(content.getvalue())
    else:
        embed_demo(content, output, demo_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--demo-notes", type=Path, default=DEMO_NOTES)
    parser.add_argument("--screenshot", type=Path, default=SCREENSHOT)
    parser.add_argument("--demo", type=Path, default=DEMO_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--draft", action="store_true", help="Allow a missing screenshot and omit the ZIP attachment")
    args = parser.parse_args()
    build(args.output, args.results, args.demo_notes, args.screenshot, args.demo, args.draft)


if __name__ == "__main__":
    main()
