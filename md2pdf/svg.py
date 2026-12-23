"""Imaxes SVG do documento, convertidas antes de Pandoc a PDF (LaTeX) ou PNG (Word).

LaTeX non entende SVG. Pandoc convérteo con rsvg-convert, que en Windows non hai de
onde instalar e que perde parte do que exportan draw.io, Excalidraw ou Figma, feito para
verse nun navegador. Un navegador hai case sempre: en Windows, Edge; e con Mermaid
instálase outro. rsvg-convert queda para cando non o hai.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import zlib
from base64 import b64encode
from collections.abc import Collection
from contextlib import suppress
from dataclasses import dataclass
from http.client import HTTPException
from importlib.util import find_spec
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from urllib.request import Request, url2pathname, urlopen
from xml.etree import ElementTree

from .cache import cache_dir, prune, store
from .diagrams.base import PNG_SCALE, RenderContext, run_tool
from .diagrams.validation import validate_output
from .process import parallel
from .programs import find_browser, fingerprint, install_commands

# Hai que cambialo cando cambia o debuxo: invalida a caché
RENDER_TAG = 'svg-v1'

# O lado longo debúxase polo menos con estes px. As sombras, os desenfoques e as
# máscaras fainos o navegador con puntos, un por px: nunha icona de 24 px víanse. Con
# máis px, as imaxes con moitos efectos tardan demasiado.
MIN_SIDE = 1000

# E os PNG non pasan destes: a páxina enteira dun A4 xa quedaría a 340 ppp, e unha
# imaxe moi grande, ao triplo, non cabería na memoria.
MAX_PNG_SIDE = 4000

_HINT = re.compile(r'\.svgz?\b|image/svg', re.IGNORECASE)
_SCHEME = re.compile(r'[A-Za-z][\w+.-]+:')      # dúas letras ou máis: C:\ é unha ruta
_SUFFIXES = frozenset({'.svg', '.svgz'})
_OTHER_TYPES = frozenset({'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif',
                          '.tiff', '.pdf', '.eps'})
_PIXELS = {'': 1, 'px': 1, 'pt': 4 / 3, 'pc': 16, 'in': 96, 'cm': 96 / 2.54,
           'mm': 96 / 25.4, 'em': 16, 'rem': 16, 'ex': 8}
_NUMBER = r'(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?'
_LENGTH = re.compile(rf'\s*\+?({_NUMBER})\s*([a-z]*)\s*', re.IGNORECASE)
_NAMESPACE = '{http://www.w3.org/2000/svg}'
_XLINK = '{http://www.w3.org/1999/xlink}'

# As de @font-face non se tocan: aí a familia é o nome da fonte que vén no SVG
_FONTS = re.compile(r'@font-face\s*\{[^}]*\}|(?<=font-family)(\s*:)([^;}!]+)', re.IGNORECASE)
_GENERIC_FONTS = frozenset({'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy',
                            'system-ui', 'inherit', 'initial', 'unset', 'revert'})
_MONOSPACED = re.compile(r'mono(?!t)|courier|consol|menlo|code', re.IGNORECASE)
_SERIF = re.compile(r'(?<!sans.)serif|times|roman|georgia|garamond|cambria|palatino'
                    r'|bookman|schoolbook', re.IGNORECASE)

# A páxina é algo maior ca a imaxe: o navegador redondea o tamaño do papel. Dentro dun
# <img>, un SVG non pode executar código nin ler outros ficheiros.
_PAGE = '''<!doctype html><meta charset="utf-8"><style>
@page {{ size: {page_width:.3f}px {page_height:.3f}px; margin: 0 }}
:root {{ color-scheme: light only }}
body {{ margin: 0 }}
img {{ display: block; width: {width:.3f}px; height: {height:.3f}px }}
</style><img src="image.svg" alt="">'''
_BROWSER_OPTIONS = (
    '--headless', '--disable-gpu', '--disable-extensions', '--no-first-run',
    '--no-pdf-header-footer', '--disable-pdf-tagging', '--disable-dev-shm-usage',
    # Como en Mermaid: sen isto non arrinca onde non hai espazos de nomes de usuario
    *(['--no-sandbox'] if sys.platform == 'linux' else []))


@dataclass
class _Image:
    data: bytes
    width: float            # tamaño natural, en px de CSS
    height: float
    output: Path            # o seu ficheiro na caché
    error: str = ''

    @property
    def scale(self) -> float:
        """Canto se amplía para debuxala."""
        return max(1.0, MIN_SIDE / max(self.width, self.height))


def may_have_images(text: str) -> bool:
    """Se paga a pena buscar imaxes SVG nun documento.

    Dun enderezo sen extensión, como os dos distintivos de shields.io, non se sabe
    de que tipo é ata que se baixa.
    """
    return bool(_HINT.search(text)) or '![' in text and bool(re.search('https?:', text))


def convert_images(tree: Path, fmt: str, *, source_dir: Path, work_dir: Path,
                   workers: int) -> tuple[bool, list[str]]:
    """Cambia as imaxes SVG da árbore de Pandoc, en JSON, por ficheiros `fmt`.

    Devolve se cambiou algunha, e os avisos. Das que non se poden converter queda a
    descrición, como fai Pandoc coas que non atopa.
    """
    nodes: dict[str, list[dict]] = {}

    def collect(node: dict) -> dict:
        if node.get('t') == 'Image' and _may_be_svg(node['c'][2][0]):
            nodes.setdefault(node['c'][2][0], []).append(node)
        return node

    document = json.loads(tree.read_text(encoding='utf-8'), object_hook=collect)
    contents = parallel(lambda source: _read(source, source_dir), nodes, workers)
    found = {source: data for source, data in zip(nodes, contents) if data is not None}
    converted, warnings = _convert(found, fmt, source_dir, work_dir, workers)
    for source, output in converted.items():
        for node in nodes[source]:
            if output:
                node['c'][2][0] = _address(output)
            else:
                node.update(t='Span', c=node['c'][:2])
    if converted:
        tree.write_text(json.dumps(document), encoding='utf-8')
    return bool(converted), warnings


# ── Lectura ───────────────────────────────────────────────────

def _address_path(address: str) -> str:
    """A ruta dun enderezo, baleira se está mal escrito."""
    try:
        return urlsplit(address).path
    except ValueError:
        return ''


def _has_suffix(source: str, suffixes: Collection[str]) -> bool:
    name = _address_path(source) if _SCHEME.match(source) else source
    return PurePosixPath(name).suffix.lower() in suffixes


def _may_be_svg(source: str) -> bool:
    if source.startswith('data:'):
        return source.startswith('data:image/svg')
    return _has_suffix(source, _SUFFIXES) or (
        source.startswith(('http://', 'https://')) and not _has_suffix(source, _OTHER_TYPES))


def _local_path(source: str, directory: Path, *, network: bool = True) -> Path | None:
    """O ficheiro que cita un documento, ou None se non o hai.

    Sen `network` non se busca noutros equipos: Windows, só con mirar se existe un
    ficheiro doutro, xa se conecta a el coa conta de quen converte.
    """
    if source.startswith('file:'):
        paths = [Path(url2pathname(_address_path(source)))]
    elif _SCHEME.match(source):
        return None
    else:
        # Pandoc e Inkscape gardan as rutas como enderezos, cos espazos en %20
        paths = [directory / source, directory / unquote(source)]
    for path in paths:
        if network or path.drive == directory.drive or not path.drive.startswith('\\\\'):
            with suppress(OSError):         # sen permiso, ou cun nome longo de máis
                if path.is_file():
                    return path
    return None


def _read(source: str, directory: Path) -> bytes | None:
    """Contido dunha imaxe SVG. None se é doutro tipo ou non se atopa: xa avisa Pandoc."""
    try:
        if not source.startswith(('http://', 'https://', 'data:')):
            path = _local_path(source, directory)
            return path.read_bytes() if path else None
        request = Request(source, headers={'User-Agent': 'md2pdf'})
        with urlopen(request, timeout=30) as answer:
            # Algúns servidores mandan os .svg coma se fosen texto
            is_svg = (answer.headers.get_content_type() == 'image/svg+xml'
                      or _has_suffix(source, _SUFFIXES))
            return answer.read() if is_svg else None
    except (OSError, ValueError, HTTPException):
        return None


def _parse(data: bytes) -> ElementTree.Element:
    """Raíz do SVG, que pode vir comprimido. ValueError se non é correcto."""
    try:
        root = ElementTree.fromstring(
            gzip.decompress(data) if data.startswith(b'\x1f\x8b') else data)
    except (ElementTree.ParseError, OSError, EOFError, zlib.error) as error:
        raise ValueError(f'non é un SVG correcto: {error}') from error
    if root.tag != _NAMESPACE + 'svg':
        raise ValueError('non empeza por <svg xmlns="http://www.w3.org/2000/svg">')
    return root


def _natural_size(root: ElementTree.Element) -> tuple[float, float]:
    """Ancho e alto en px: os de width e height ou, se faltan, os do viewBox."""
    def length(name: str) -> float | None:
        match = _LENGTH.fullmatch(root.get(name, ''))
        unit = _PIXELS.get(match[2].lower()) if match else None     # % depende do sitio
        return float(match[1]) * unit or None if unit else None

    width, height = length('width'), length('height')
    box = [float(number) for number in re.findall(f'-?{_NUMBER}', root.get('viewBox', ''))]
    if len(box) == 4 and min(box[2:]) > 0:
        ratio = box[2] / box[3]
        if not width and not height:
            width, height = box[2:]
        width, height = width or height * ratio, height or width / ratio
    # Os valores de CSS para o que non di canto mide
    return width or 300, height or 150


def _embed_files(root: ElementTree.Element, directory: Path) -> list[str]:
    """Mete no SVG as fotos que cita. Devolve as que non se atopan."""
    lost: dict[str, None] = {}
    for tag in ('image', 'feImage'):
        for element in root.iter(_NAMESPACE + tag):
            for name in ('href', _XLINK + 'href'):
                target = element.get(name, '')
                if not target or target.startswith(('#', 'data:')):
                    continue
                path = _local_path(target, directory, network=False)
                try:
                    data = b64encode(path.read_bytes()).decode() if path else ''
                except OSError:
                    data = ''
                if data:
                    kind = mimetypes.guess_type(path.name)[0] or 'image/png'
                    element.set(name, f'data:{kind};base64,{data}')
                else:
                    lost[target] = None
    return list(lost)


def _complete_fonts(root: ElementTree.Element) -> None:
    """Remata as listas de fontes nunha familia xenérica.

    Un SVG feito noutro equipo adoita pedir fontes que neste non hai, e sen familia
    xenérica o navegador pon Times. rsvg-convert poñía unha parecida.
    """
    def complete(names: str) -> str:
        if names.split(',')[-1].strip().lower() in _GENERIC_FONTS or '(' in names:
            return names
        generic = ('monospace' if _MONOSPACED.search(names) else
                   'serif' if _SERIF.search(names) else 'sans-serif')
        return f'{names}, {generic}'

    def in_css(css: str) -> str:
        return _FONTS.sub(lambda match: match[1] + complete(match[2]) if match[1]
                          else match[0], css)

    for element in root.iter():
        if element.get('font-family'):
            element.set('font-family', complete(element.get('font-family')))
        if 'font-family' in element.get('style', ''):
            element.set('style', in_css(element.get('style')))
        if element.tag == _NAMESPACE + 'style' and element.text:
            element.text = in_css(element.text)


# ── Conversión e caché ────────────────────────────────────────

def _convert(sources: dict[str, bytes], fmt: str, source_dir: Path, work_dir: Path,
             workers: int) -> tuple[dict[str, Path | None], list[str]]:
    """O ficheiro de cada imaxe, ou None se non se puido converter, e os avisos."""
    browser = find_browser() if find_spec('pymupdf') else None
    program = browser or shutil.which('rsvg-convert')
    if not sources or fmt == 'png' and not browser:
        return {}, []           # Pandoc sabe poñer o SVG en Word
    if not program:
        return dict.fromkeys(sources), [_missing_message(len(sources))]

    cache = cache_dir(work_dir)
    images: dict[str, _Image] = {}
    pending: dict[Path, _Image] = {}
    converted: dict[str, Path | None] = {}
    warnings: list[str] = []
    for source, data in sources.items():
        try:
            root = _parse(data)
            width, height = _natural_size(root)
        except ValueError as error:
            converted[source] = None
            warnings.append(f'{_label(source)}: {error}')
            continue
        path = _local_path(source, source_dir)
        # Un que se baixou non ten por que ler nada deste equipo
        lost = _embed_files(root, path.parent) if path else []
        if lost:
            names = ', '.join(map(_label, lost))
            warnings.append(f'{_label(source)}: non se atopa {names}, que leva dentro')
        _complete_fonts(root)
        data = ElementTree.tostring(root)
        key = hashlib.sha256(json.dumps([RENDER_TAG, fingerprint(program)]).encode() + data)
        output = cache / f'{key.hexdigest()[:32]}.{fmt}'
        images[source] = pending.get(output) or _Image(data, width, height, output)
        if output not in pending and not _reuse(output, fmt):
            pending[output] = images[source]
    if pending:
        _draw(list(pending.values()), fmt, program, cache, workers)
        prune(cache)
    for source, image in images.items():
        converted[source] = None if image.error else image.output
        if image.error:
            warnings.append(f'{_label(source)}: {image.error}')
    return converted, warnings


def _reuse(output: Path, fmt: str) -> bool:
    try:
        validate_output(output, fmt)
        os.utime(output)                    # prune() retira o que non se usa
    except (ValueError, OSError):
        return False
    return True


def _draw(images: list[_Image], fmt: str, program: str, cache: Path, workers: int) -> None:
    """Deixa cada imaxe na caché, ou o seu erro."""
    with tempfile.TemporaryDirectory(prefix='render-', dir=cache,
                                     ignore_cleanup_errors=True) as temporary:
        def prepare(image: _Image) -> Path:
            directory = Path(temporary, image.output.stem)
            directory.mkdir()
            (directory / 'image.svg').write_bytes(image.data)
            context = RenderContext(fmt, temp_dir=directory)
            if Path(program).stem == 'rsvg-convert':
                command = [program, '-f', 'pdf', '-a', '--dpi-x', '96', '--dpi-y', '96',
                           '-o', str(directory / 'image.pdf'), str(directory / 'image.svg')]
            else:
                command = _browser_command(program, image, directory)
            image.error = run_tool(command, context)
            return directory

        # PyMuPDF non se pode usar desde varios fíos
        for image, directory in zip(images, parallel(prepare, images, workers)):
            result = directory / f'image.{fmt}'
            try:
                if not image.error:
                    if (directory / 'page.html').exists():
                        _fit(directory / 'page.pdf', image, result)
                    validate_output(result, fmt)
                    store(result, image.output)
            except Exception as error:      # os de MuPDF non teñen unha clase común
                image.error = f'non se puido debuxar: {error}'


def _browser_command(browser: str, image: _Image, directory: Path) -> list[str]:
    width, height = image.width * image.scale, image.height * image.scale
    page = directory / 'page.html'
    page.write_text(_PAGE.format(width=width, height=height, page_width=width + 2,
                                 page_height=height + 2), encoding='utf-8')
    return [browser, *_BROWSER_OPTIONS, f'--user-data-dir={directory / "perfil"}',
            f'--print-to-pdf={directory / "page.pdf"}', page.as_uri()]


def _fit(printed: Path, image: _Image, result: Path) -> None:
    """Saca a imaxe da páxina que imprimiu o navegador, no seu tamaño natural."""
    import pymupdf
    points = image.scale * .75
    with pymupdf.open(printed) as source, pymupdf.open() as document:
        area = pymupdf.Rect(0, 0, image.width * points, image.height * points)
        if result.suffix == '.png':
            # Cos ppp dentro, Word e Pandoc saben canto mide
            zoom = min(max(PNG_SCALE, image.scale), MAX_PNG_SIDE / max(image.width, image.height))
            picture = source[0].get_pixmap(matrix=pymupdf.Matrix(zoom / points, zoom / points),
                                           clip=area, alpha=True)
            picture.set_dpi(round(96 * zoom), round(96 * zoom))
            picture.save(result)
        else:
            page = document.new_page(width=image.width * .75, height=image.height * .75)
            page.show_pdf_page(page.rect, source, 0, clip=area)
            document.save(result, garbage=3, deflate=True)


# ── Mensaxes ──────────────────────────────────────────────────

def _address(path: Path) -> str:
    """A ruta tal como a garda Pandoc nunha imaxe."""
    return path.as_posix().replace('%', '%25').replace(' ', '%20')


def _label(source: str) -> str:
    return source if len(source) <= 60 else source[:59] + '…'


def _missing_message(count: int) -> str:
    what = 'unha imaxe' if count == 1 else f'{count} imaxes'
    if find_browser():
        return (f'{what} sen converter: falta a biblioteca PyMuPDF; instálaa '
                'install-md2pdf.py, ou pip no Python de md2pdf')
    return (f'{what} sen converter: fai falta un navegador (Edge, Chrome ou Chromium) ou '
            'rsvg-convert. Para instalalo: ' + ' e '.join(install_commands('rsvg-convert')))
