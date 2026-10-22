"""Create the sample upload files in data/samples/ (run once; outputs are committed).

* catch_sheet_printed.png (+ _truth.json): a typed BMU catch sheet that Tesseract can read
* audio/v1.wav, v2.wav, v3.wav: placeholder audio for the simulated speech-to-text engine
"""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"

ROWS = [
    ("14/10/26", "Takaungu", "Upendo", 4, "gillnet", [("Pweza", 7.0)], [400]),
    ("14/10/26", "Takaungu", "Neema", 2, "handline", [("Changu", 11.5)], [360]),
    ("14/10/26", "Takaungu", "Subira", 3, "basket trap", [("Tafi", 12.0), ("Pono", 6.0)], [320, 250]),
    ("15/10/26", "Takaungu", "Amani", 5, "ring net", [("Kolekole", 22.0)], [350]),
    ("15/10/26", "Takaungu", "Furaha", 2, "speargun", [("Pono", 4.5)], [240]),
    ("15/10/26", "Takaungu", "Imani", 3, "handline", [("Kamba", 2.0)], [1850]),
]


def font(size: int, bold: bool = False):
    for name in (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def catch_sheet():
    img = Image.new("RGB", (1700, 900), "white")
    d = ImageDraw.Draw(img)
    d.text((60, 40), "BEACH MANAGEMENT UNIT - DAILY CATCH SHEET", font=font(34, True), fill="black")
    d.text((60, 95), "BMU: Takaungu      Recorder: F. Juma      (synthetic sample)", font=font(26), fill="black")
    cols = [60, 230, 420, 590, 680, 900, 1350]
    heads = ["Date", "Site", "Boat", "Crew", "Gear", "Species kg", "Price/kg"]
    y = 170
    for x, h in zip(cols, heads):
        d.text((x, y), h, font=font(26, True), fill="black")
    d.line((60, y + 42, 1640, y + 42), fill="black", width=2)
    truth = []
    for i, (date, site, boat, crew, gear, catch, prices) in enumerate(ROWS, 1):
        y += 80
        catch_txt = " / ".join(f"{sp} {kg:g}" for sp, kg in catch)
        price_txt = " / ".join(str(p) for p in prices)
        for x, v in zip(cols, [date, site, boat, str(crew), gear, catch_txt, price_txt]):
            d.text((x, y), v, font=font(28), fill="black")
        for (sp, kg), p in zip(catch, prices):
            truth.append({"row": i, "date": date, "landing_site": site, "vessel": boat, "crew": crew, "gear": gear,
                          "species_local": sp.lower(), "weight_kg": kg, "price_kes_per_kg": p})
    img.save(SAMPLES / "catch_sheet_printed.png")
    (SAMPLES / "catch_sheet_printed_truth.json").write_text(json.dumps(
        {"description": "Typed catch sheet (synthetic). Answer key for OCR evaluation.", "image": "catch_sheet_printed.png",
         "expected_records": truth}, indent=2), encoding="utf-8")


def tones():
    (SAMPLES / "audio").mkdir(exist_ok=True)
    for i, f in enumerate([440, 523, 659], 1):
        with wave.open(str(SAMPLES / "audio" / f"v{i}.wav"), "w") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            frames = b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * f * t / 16000))) for t in range(16000))
            w.writeframes(frames)


if __name__ == "__main__":
    catch_sheet()
    tones()
    print("Sample assets written to", SAMPLES)
