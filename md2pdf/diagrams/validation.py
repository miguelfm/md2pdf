"""Comprobación das imaxes que devolven os renderizadores.

Sen bibliotecas só se mira a estrutura; con PyMuPDF (PDF) e Pillow (PNG) vese
tamén se hai algo debuxado.
"""
from __future__ import annotations

import importlib.util
import math
import re
import struct
import zlib
from pathlib import Path
from xml.etree import ElementTree

from .common import TARGET_FONT_PT, dominant_font_size, natural_size_px

# Definicións que non se ven por si soas
_SVG_DEFINITIONS = frozenset({'defs', 'clipPath', 'mask', 'marker', 'symbol', 'metadata'})
_SVG_GRAPHICS = frozenset({'path', 'rect', 'circle', 'ellipse', 'line', 'polyline',
                           'polygon', 'text', 'image', 'use', 'foreignObject'})
_POINTS_PER_UNIT = {'pt': 1.0, 'px': 0.75, 'in': 72.0, 'cm': 72 / 2.54, 'mm': 72 / 25.4}


def validation_warning(fmt: str) -> str | None:
    """Aviso se falta a biblioteca que permite a comprobación completa."""
    if fmt == 'pdf' and importlib.util.find_spec('pymupdf') is None:
        level = 'estrutural' if importlib.util.find_spec('pypdf') else 'básica (cabeceira e final)'
        return (f'validación PDF {level}; instala PyMuPDF para detectar páxinas '
                'en branco e estimar a lexibilidade')
    if fmt == 'png' and importlib.util.find_spec('PIL') is None:
        return 'validación PNG estrutural; instala Pillow para comprobar a decodificación'
    return None


def validate_output(path: Path, fmt: str) -> None:
    """Lanza ValueError para saídas truncadas, incorrectas ou baleiras detectables.

    Non demostra que unha figura sexa semanticamente correcta ou lexible.
    """
    check = {'svg': _check_svg, 'pdf': _check_pdf, 'png': _check_png}[fmt]
    try:
        check(path, path.read_bytes())
    except Exception as error:
        raise ValueError(f'saída {fmt.upper()} inválida: {error}') from error


def _check_svg(path: Path, data: bytes) -> None:
    root = ElementTree.fromstring(data)
    if root.tag.split('}')[-1] != 'svg':
        raise ValueError('a raíz non é svg')

    def graphical(node: ElementTree.Element) -> bool:
        tag = node.tag.split('}')[-1]
        return tag not in _SVG_DEFINITIONS and (
            tag in _SVG_GRAPHICS or any(map(graphical, node)))

    if not graphical(root):
        raise ValueError('SVG sen elementos gráficos')
    viewbox = root.get('viewBox')
    if viewbox:
        values = [float(value) for value in viewbox.replace(',', ' ').split()]
        if len(values) != 4 or not all(map(math.isfinite, values)) or min(values[2:]) <= 0:
            raise ValueError('viewBox inválido')


def _check_pdf(path: Path, data: bytes) -> None:
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:
        raise ValueError('PDF truncado ou cabeceira incorrecta')
    try:
        import pymupdf
    except ImportError:
        try:
            from pypdf import PdfReader
        except ImportError:
            return
        pages = PdfReader(path).pages
        if len(pages) != 1 or not pages[0].get_contents():
            raise ValueError('o PDF debe conter unha páxina con contido')
        return
    with pymupdf.open(path) as document:
        if len(document) != 1 or document.is_repaired:
            raise ValueError('PDF danado ou con máis dunha páxina')
        page = document[0]
        if page.rect.is_empty or page.rect.is_infinite:
            raise ValueError('dimensións PDF incorrectas')
        # A canle alfa preserva gráficos brancos para fondos escuros.
        pixels = page.get_pixmap(matrix=pymupdf.Matrix(.5, .5),
                                 colorspace=pymupdf.csGRAY, alpha=True)
        if not pixels.samples or max(pixels.samples[1::2]) == 0:
            raise ValueError('PDF visualmente baleiro')


def _check_png(path: Path, data: bytes) -> None:
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('cabeceira PNG incorrecta')
    position, kinds = 8, []
    while position < len(data):
        length = struct.unpack('>I', data[position:position + 4])[0]
        end = position + 8 + length
        kind, payload = data[position + 4:position + 8], data[position + 8:end]
        if zlib.crc32(kind + payload) != struct.unpack('>I', data[end:end + 4])[0]:
            raise ValueError('CRC PNG incorrecto')
        if not kinds and (kind != b'IHDR' or length != 13
                          or min(struct.unpack('>II', payload[:8])) <= 0):
            raise ValueError('dimensións PNG incorrectas')
        kinds.append(kind)
        position = end + 4
    if not kinds or kinds[-1] != b'IEND' or b'IDAT' not in kinds:
        raise ValueError('PNG incompleto')
    try:
        from PIL import Image
    except ImportError:
        return
    with Image.open(path) as picture:
        if picture.convert('RGBA').getchannel('A').getbbox() is None:
            raise ValueError('PNG totalmente transparente')


def pdf_font_warning(path: Path, width: str, textwidth: float,
                     target: float = TARGET_FONT_PT) -> str | None:
    """Avisa se a letra que máis se usa queda máis dun 10 % por debaixo do obxectivo.

    Pasa cando o diagrama non cabe na liña ao tamaño obxectivo e se reduce, ou
    cando un width manual o encolle. É unha estimación: usa o ancho de texto de
    referencia do motor e non mide texto convertido a contornos.
    """
    match = re.fullmatch(r'([\d.]+)(%|pt|px|in|cm|mm)', width)
    font, size = dominant_font_size(path, 'pdf'), natural_size_px(path, 'pdf')
    if not match or not font or not size:
        return None
    value, unit = float(match.group(1)), match.group(2)
    final_width = textwidth * value / 100 if unit == '%' else value * _POINTS_PER_UNIT[unit]
    effective = font * final_width / size[0]
    if effective >= 0.9 * target:
        return None
    return (f'texto de {effective:.1f} pt (obxectivo {target:g} pt): '
            'o diagrama non cabe ao tamaño do texto; oriéntao en '
            'vertical, acurta as etiquetas, divídeo ou quita o width')
