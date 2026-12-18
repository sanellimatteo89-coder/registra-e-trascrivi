"""Rigenera le guide in PDF con Chrome/Chromium headless:
- guida.html               → Guida-Registra-e-trascrivi.pdf
- guida-mac-corpo.html     → Guida-Mac.pdf (usa lo stile di guida.html)
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

qui = Path(__file__).resolve().parent
chrome = next((c for c in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
               if shutil.which(c)), None) or sys.exit("Serve Chrome o Chromium")


def pdf(html: Path, nome: str) -> None:
    subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={qui / nome}", html.as_uri()], check=True, stderr=subprocess.DEVNULL)
    print(qui / nome)


pdf(qui / "guida.html", "Guida-Registra-e-trascrivi.pdf")

# La guida per Mac riusa l'intestazione e lo stile della guida generale
testa = (qui / "guida.html").read_text(encoding="utf-8").split("<body>")[0]
testa = re.sub(r"<title>.*?</title>", "<title>Registra e trascrivi – Guida per Mac</title>", testa)
tmp = qui / "_guida-mac.html"
tmp.write_text(testa + "<body>\n" + (qui / "guida-mac-corpo.html").read_text(encoding="utf-8")
               + "\n</body>\n</html>\n", encoding="utf-8")
try:
    pdf(tmp, "Guida-Mac.pdf")
finally:
    tmp.unlink()
