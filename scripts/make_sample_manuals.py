"""Make two sample manuals of machines that do not exist, for the demo and for trying the assistant without real manuals.

Run: pip install reportlab && python scripts/make_sample_manuals.py
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PAGE = (595, 640)
OUT = Path(__file__).resolve().parents[1] / "data" / "sample" / "manuals"
INK, STEEL, PALE, BLUE, ORANGE, RED = (colors.HexColor(c) for c in ("#22303c", "#8fa3b3", "#e9eef2", "#2f6f8f", "#e8710a", "#c62828"))
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=15, textColor=INK, spaceAfter=7)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9.5, leading=12.5, spaceAfter=0)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=17, leading=22, spaceAfter=10, textColor=BLUE)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=8, spaceAfter=6)
CAPTION = ParagraphStyle("caption", parent=BODY, fontSize=9.5, alignment=TA_CENTER, spaceBefore=4, spaceAfter=12)
SAFE = ParagraphStyle("safe", parent=BODY, borderColor=ORANGE, borderWidth=1, borderPadding=7, backColor=colors.HexColor("#fff6ec"), spaceBefore=14, spaceAfter=16)


class Picture(Flowable):
    """A line drawing with labels. `draw_on` gets the canvas."""

    def __init__(self, draw_on, height, width=440):
        super().__init__()
        self.draw_on, self.width, self.height = draw_on, width, height

    def draw(self):
        self.canv.setLineJoin(1)
        box(self.canv, -14, 0, self.width + 28, self.height, line=PALE, r=6, width=1)     # a frame keeps the drawing and its labels together
        self.draw_on(self.canv)


def box(c, x, y, w, h, fill=colors.white, line=INK, r=3, width=1.3):
    c.setFillColor(fill)
    c.setStrokeColor(line)
    c.setLineWidth(width)
    c.roundRect(x, y, w, h, r, fill=1)


def disc(c, x, y, r, fill=colors.white):
    c.setFillColor(fill)
    c.setStrokeColor(INK)
    c.setLineWidth(1.3)
    c.circle(x, y, r, fill=1)


def label(c, text, x, y, to, left=False):
    """A name with a line to the part."""
    c.setStrokeColor(ORANGE)
    c.setLineWidth(.9)
    c.line(x, y, *to)
    c.setFillColor(ORANGE)
    c.circle(*to, 2, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica", 9)
    (c.drawRightString if left else c.drawString)(x - 4 if left else x + 4, y - 3, text)


def mill(c):
    box(c, 120, 10, 210, 48, PALE)
    box(c, 140, 58, 170, 14, STEEL)
    box(c, 245, 72, 58, 150, PALE)
    box(c, 165, 150, 92, 58, colors.white)
    box(c, 193, 112, 34, 38, STEEL)
    c.setFillColor(INK)
    c.rect(206, 88, 8, 24, fill=1)
    box(c, 300, 150, 56, 66, colors.white)
    for k in range(6):
        disc(c, 312 + 16 * (k % 3), 196 - 26 * (k // 3), 5, STEEL)
    box(c, 72, 96, 46, 70, colors.white)
    box(c, 78, 122, 34, 36, BLUE)
    label(c, "Control panel", 60, 196, (92, 164), left=True)
    label(c, "Spindle head", 150, 228, (190, 206), left=True)
    label(c, "Tool changer", 372, 228, (340, 214))
    label(c, "Column", 372, 120, (302, 120))
    label(c, "Table", 372, 65, (308, 65))
    label(c, "Machine base", 372, 30, (328, 30))


def coolant(c):
    box(c, 60, 20, 200, 80, PALE)
    c.setFillColor(colors.HexColor("#bcd9e6"))
    c.rect(62, 22, 196, 48, stroke=0, fill=1)
    box(c, 200, 84, 34, 44, STEEL)
    c.setStrokeColor(BLUE)
    c.setLineWidth(4)
    c.lines([(217, 128, 217, 170), (217, 170, 330, 170), (330, 170, 330, 150)])
    box(c, 300, 112, 60, 38, colors.white)
    for x in (308, 330, 352):
        c.setFillColor(BLUE)
        c.wedge(x - 7, 92, x + 7, 118, 240, 60, fill=1, stroke=0)
    disc(c, 90, 60, 9)
    label(c, "Level gauge", 70, 130, (90, 68), left=True)
    label(c, "Coolant pump", 120, 160, (205, 122), left=True)
    label(c, "Three nozzles", 384, 100, (354, 104))
    label(c, "Spindle head", 384, 140, (358, 132))
    label(c, "Coolant tank", 300, 40, (258, 40))


def changer(c):
    from math import cos, pi, sin
    disc(c, 220, 108, 84, PALE)
    disc(c, 220, 108, 26, STEEL)
    for k in range(12):
        x, y = 220 + 64 * cos(k * pi / 6), 108 + 64 * sin(k * pi / 6)
        disc(c, x, y, 11)
        c.setFillColor(INK)
        c.setFont("Helvetica", 8)
        c.drawCentredString(x, y - 3, str(k + 1))
    box(c, 300, 92, 60, 32, colors.white)
    box(c, 118, 96, 20, 24, ORANGE)
    label(c, "S4 Magazine sensor", 100, 150, (128, 118), left=True)
    label(c, "Magazine motor", 372, 180, (226, 112))
    label(c, "Change arm", 376, 108, (356, 108))


def screen(c):
    box(c, 70, 6, 300, 190, colors.HexColor("#20313d"), r=8)
    c.setFillColor(BLUE)
    c.rect(82, 160, 276, 24, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(92, 168, "SPINDLE WARM-UP")
    c.setFont("Helvetica", 10)
    for k, (a, b) in enumerate((("Speed", "2000 rpm"), ("Time left", "12 min"), ("Bearing temperature", "31 C"))):
        c.drawString(92, 138 - 22 * k, a)
        c.drawRightString(348, 138 - 22 * k, b)
    for k, t in enumerate(("START", "STOP", "SKIP", "BACK")):
        box(c, 84 + 70 * k, 18, 62, 24, colors.HexColor("#dfe7ec"), r=4)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(115 + 70 * k, 27, t)


def pump(c):
    box(c, 90, 20, 250, 14, STEEL)
    box(c, 110, 34, 100, 74, PALE)
    for k in range(7):
        c.setStrokeColor(STEEL)
        c.line(122 + 13 * k, 40, 122 + 13 * k, 102)
    box(c, 210, 62, 26, 16, STEEL)
    disc(c, 280, 72, 42, PALE)
    disc(c, 280, 72, 14, STEEL)
    box(c, 268, 112, 24, 44, colors.white)
    box(c, 320, 60, 54, 24, colors.white)
    disc(c, 280, 172, 16)
    c.setStrokeColor(RED)
    c.line(280, 172, 290, 181)
    label(c, "Motor", 90, 130, (140, 104), left=True)
    label(c, "Shaft seal", 200, 150, (222, 76), left=True)
    label(c, "Pressure gauge", 330, 184, (296, 174))
    label(c, "Discharge port", 330, 140, (290, 140))
    label(c, "Suction port", 384, 72, (372, 72))


def table(rows, widths):
    cells = [[Paragraph(c, HEAD if i == 0 else CELL) for c in row] for i, row in enumerate(rows)]
    t = Table(cells, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLUE), ("GRID", (0, 0), (-1, -1), .7, STEEL), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def p(text):
    return Paragraph(text, BODY)


def write(name, title, story):
    def footer(c, doc):
        c.setFont("Helvetica", 8.5)
        c.setFillColor(STEEL)
        c.drawString(56, 32, "Sample manual of a machine that does not exist")
        c.drawRightString(PAGE[0] - 56, 32, f"{doc.page}")
    OUT.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(OUT / name), pagesize=PAGE, title=title, author="Farzaneh Kargozari", leftMargin=56, rightMargin=56, topMargin=56, bottomMargin=60,
                      invariant=1).build(story, onFirstPage=footer, onLaterPages=footer)


write("NOVA Mill 200 User Manual.pdf", "NOVA Mill 200 User Manual", [
    Paragraph("NOVA Mill 200 User Manual", H1), p("This manual explains how to operate the NOVA Mill 200, a vertical milling machine with an automatic tool changer."),
    Picture(mill, 250), Paragraph("Fig. 1 Main parts of the machine", CAPTION),
    p("The spindle head moves along the column. The table carries the work. The tool changer stands at the side of the spindle head and holds twelve tools."), PageBreak(),
    Paragraph("1. Safety", H1), Paragraph("1.1 Before you work on the machine", H2),
    Paragraph("<b>WARNING</b><br/>Turn off the main power and close the air valve before you open a cover. Moving parts can injure you.", SAFE),
    p("Only trained staff may repair the machine. Wear safety glasses. Keep your hands away from the tool changer while the machine is on."),
    p("Never use compressed air to clean the tool changer. The air can blow chips into the magazine bearings. Use a brush and a dry cloth."), PageBreak(),
    Paragraph("2. Technical data", H1), table([("Item", "Value", "Note"), ("Spindle speed", "60 to 9000 rpm", "Above 6000 rpm, warm up the spindle first"), ("Tool places", "12", "Tools up to 90 mm wide"),
        ("Air pressure", "0.6 MPa", "Dry and filtered air"), ("Coolant tank", "180 litres", "Water-soluble coolant"), ("Weight", "2400 kg", "Without the coolant")], [120, 130, 230]),
    Spacer(1, 16), Paragraph("2.1 Bolts and torque", H2), table([("Part", "Bolt", "Torque"), ("Spindle cover", "M6", "9 Nm"), ("Tool changer arm", "M8", "22 Nm"), ("Motor plate", "M10", "44 Nm"), ("Machine base", "M16", "180 Nm")], [170, 110, 110]), PageBreak(),
    Paragraph("3. Operation", H1), Paragraph("3.1 Start the spindle by hand", H2), p("The spindle starts only when all of these conditions are met:"),
    p("a) The control power is on."), p("b) The machine is in MANUAL mode."), p("c) A tool is clamped in the spindle."), p("d) The front door is closed."),
    p("Press SPINDLE START on the control panel. To stop the spindle, press SPINDLE STOP."), Paragraph("3.2 Warm up the spindle", H2),
    p("Warm up the spindle for 15 minutes at 2000 rpm when the machine was off for more than one day. The screen shows the time that is left."),
    Picture(screen, 205), Paragraph("Fig. 2 Screen during the spindle warm-up", CAPTION), PageBreak(),
    Paragraph("4. Coolant", H1), Picture(coolant, 185), Paragraph("Fig. 3 Coolant system", CAPTION),
    p("Three nozzles on the spindle head supply the coolant. Each nozzle can be turned by hand to a different angle."),
    p("Check the level gauge every morning. Fill the tank when the level is below one third. Change the coolant every three months."),
    Paragraph("<b>CAUTION</b><br/>Coolant can irritate the skin. Wear gloves when you fill or clean the tank.", SAFE), PageBreak(),
    Paragraph("5. Tool changer", H1), Picture(changer, 205), Paragraph("Fig. 4 Tool changer and magazine", CAPTION),
    p("The magazine holds twelve tools. Sensor S4 reports that the magazine is in its position. The change arm moves only when S4 is on."),
    p("If the machine was stopped during a tool change, turn the magazine back to place 1 in MANUAL mode before you start again."), PageBreak(),
    Paragraph("6. Troubleshooting", H1), table([("Fault", "Possible cause", "Remedy"),
        ("Spindle vibrates at high speed", "1. The tool is out of balance<br/>2. The spindle bearing is worn<br/>3. The tool holder is dirty", "1. Balance the tool or use another one<br/>2. Turn off the main power and call the service to replace the bearing<br/>3. Clean the tool holder and the spindle taper with a dry cloth"),
        ("Tool changer stops halfway", "1. The air pressure is too low<br/>2. Sensor S4 is dirty<br/>3. The change arm is blocked by chips", "1. Set the air pressure to 0.6 MPa<br/>2. Clean sensor S4 with a dry cloth<br/>3. Turn off the main power and remove the chips with a brush"),
        ("No coolant at the nozzles", "1. The tank is empty<br/>2. The filter is blocked<br/>3. The coolant pump does not run", "1. Fill the tank<br/>2. Clean the filter under the pump<br/>3. Check the pump fuse F7"),
        ("Spindle is too hot", "1. The spindle was not warmed up<br/>2. The bearing has too little oil", "1. Run the warm-up for 15 minutes<br/>2. Fill the oil unit and press LUBRICATE")], [125, 160, 195]),
])
write("HELIOS Pump 40 Service Guide.pdf", "HELIOS Pump 40 Service Guide", [
    Paragraph("HELIOS Pump 40 Service Guide", H1), p("This guide is for the service of the HELIOS Pump 40, a centrifugal pump for clean water."), Picture(pump, 205), Paragraph("Fig. 1 Parts of the pump", CAPTION),
    p("The motor turns the wheel through a short shaft. The shaft seal keeps the water inside the pump."), PageBreak(),
    Paragraph("1. Service plan", H1), table([("Task", "How often", "Time"), ("Look for leaks at the shaft seal", "Every week", "5 minutes"), ("Grease the motor bearing", "Every six months", "15 minutes"), ("Replace the shaft seal", "Every two years", "90 minutes")], [220, 120, 100]),
    Paragraph("1.1 Replace the shaft seal", H2),
    Paragraph("<b>DANGER</b><br/>Electric shock. Disconnect the pump from the power supply before you open the housing.", SAFE),
    p("1. Close the valves at the suction port and the discharge port."), p("2. Open the drain plug and let the water run out."), p("3. Remove the four housing bolts and pull off the housing."),
    p("4. Take out the old seal and clean its seat."), p("5. Press in the new seal by hand. Do not use a hammer."), p("6. Tighten the housing bolts to 25 Nm."), PageBreak(),
    Paragraph("2. Troubleshooting", H1), table([("Fault", "Possible cause", "Remedy"),
        ("Pump gives no water", "1. Air in the suction pipe<br/>2. The suction valve is closed<br/>3. The motor turns the wrong way", "1. Fill the pump with water and bleed the air<br/>2. Open the suction valve<br/>3. Let an electrician swap two phases of the motor"),
        ("Pump leaks at the shaft", "1. The shaft seal is worn<br/>2. The housing bolts are loose", "1. Replace the shaft seal, see section 1.1<br/>2. Tighten the housing bolts to 25 Nm"),
        ("Pump is loud", "1. The pump runs dry<br/>2. The motor bearing is worn", "1. Stop the pump and check the water level<br/>2. Replace the motor bearing")], [125, 160, 195]),
])
print(f"Two sample manuals are in {OUT}")
