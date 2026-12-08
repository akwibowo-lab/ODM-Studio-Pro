"""
Alias modul Halaman Proses ODM (ui/pages/proses.py).
Mengekspor ProcessPage dari process_page.py agar kedua konvensi penamaan kompatibel.
"""

from ui.pages.process_page import ProcessPage, ProcessSignals

__all__ = ["ProcessPage", "ProcessSignals"]
