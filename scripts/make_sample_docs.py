"""Generate mock document images for demoing the vision-extraction path."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets" / "samples"
OUT.mkdir(parents=True, exist_ok=True)


def _doc(lines: list[str], name: str) -> None:
    img = Image.new("RGB", (760, 520), "white")
    d = ImageDraw.Draw(img)
    y = 30
    for ln in lines:
        d.text((40, y), ln, fill="black")
        y += 34
    d.rectangle([20, 20, 740, 500], outline="#888", width=2)
    img.save(OUT / name)
    print("wrote", OUT / name)


def main() -> None:
    _doc([
        "Dr. Arun Sharma, MBBS, MD (Internal Medicine)",
        "Reg. No: KA/45678/2015",
        "City Medical Centre, MG Road, Bengaluru",
        "-------------------------------------------",
        "Patient: Rajesh Kumar     Date: 01-Nov-2024",
        "Diagnosis: Viral Fever",
        "Rx: Tab Paracetamol 650mg  1-1-1 x 5 days",
        "    Tab Vitamin C 500mg     0-0-1 x 7 days",
        "Investigations: CBC, Dengue NS1",
    ], "prescription.png")
    _doc([
        "CITY MEDICAL CENTRE",
        "GSTIN: 29XXXXX1234X1ZX",
        "Bill No: CMC/2024/08321   Date: 01-Nov-2024",
        "-------------------------------------------",
        "Patient Name: Rajesh Kumar",
        "Consultation Fee (OPD) .............. 1000.00",
        "CBC (Complete Blood Count) .......... 200.00",
        "Dengue NS1 Antigen Test ............. 300.00",
        "Total Amount: ....................... 1500.00",
    ], "hospital_bill.png")


if __name__ == "__main__":
    main()
