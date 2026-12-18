"""Rigenera docs/guida/Guida-Registra-e-trascrivi.pdf da guida.html con Chrome/Chromium headless."""
import shutil, subprocess, sys
from pathlib import Path
qui = Path(__file__).resolve().parent
chrome = next((c for c in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
               if shutil.which(c)), None) or sys.exit("Serve Chrome o Chromium")
subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={qui / 'Guida-Registra-e-trascrivi.pdf'}",
                (qui / "guida.html").as_uri()], check=True, stderr=subprocess.DEVNULL)
print(qui / "Guida-Registra-e-trascrivi.pdf")
