#!/usr/bin/env python3
"""Punto de entrada: python md2pdf_runner.py documento.md

Serve tal cal no repositorio e tamén instalado en Windows, onde o chama
md2pdf.cmd. En Linux, o instalador crea ~/.local/bin/md2pdf.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from md2pdf.__main__ import main  # noqa: E402

if __name__ == '__main__':      # os procesos de --jobs volven importar este ficheiro
    main()
