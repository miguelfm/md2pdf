"""Substitúe os bloques de diagrama do Markdown polas súas imaxes.

Un diagrama que só se amosa como exemplo dentro doutro bloque de código non se
toca, e un que non se pode debuxar queda como código e cóntase nos erros.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ..markdown import Region, code_language, fences
from ..process import parallel
from .base import BOOLEAN, BaseRenderer, RenderContext
from .cache import cache_dir, prune
from .common import FORMAT_BY_ENGINE, TEXTWIDTH_PT, figure, width_attr
from .renderers import RENDERERS
from .validation import pdf_font_warning, validate_output, validation_warning

# Cada diagrama de Mermaid arranca un Chromium: máis á vez xa non compensa
MAX_WORKERS = min(4, os.cpu_count() or 1)

_DIMENSION = re.compile(r'(\d+(?:\.\d+)?|\.\d+)(?:%|px|pt|cm|mm|in)')
_IDENTIFIER = re.compile(r'[A-Za-z][\w:.-]*')


@dataclass
class DiagramStats:
    """Reconto e mensaxes, por tipo de diagrama."""
    new: dict[str, int] = field(default_factory=dict)
    cached: dict[str, int] = field(default_factory=dict)
    errors: dict[str, list[str]] = field(default_factory=dict)
    warnings: dict[str, list[str]] = field(default_factory=dict)

    def add(self, name: str) -> None:
        for counter in (self.new, self.cached):
            counter.setdefault(name, 0)
        for messages in (self.errors, self.warnings):
            messages.setdefault(name, [])


@dataclass
class _Diagram:
    region: Region
    renderer: BaseRenderer
    fmt: str
    number: int                         # entre os do seu tipo
    options: dict[str, str] = field(default_factory=dict)
    executable: str = ''
    output: Path | None = None          # o seu ficheiro na caché
    error: str = ''

    @property
    def render_options(self) -> dict[str, str]:
        """As opcións que cambian o debuxo; o ancho ou o pé non o fan."""
        return {key: value for key, value in self.options.items()
                if key in self.renderer.options}

    @property
    def external(self) -> bool:
        return self.renderer.uses_external_files(self.region.body)


def process_diagrams(text: str, engine: str,
                     renderers: Iterable[BaseRenderer] = RENDERERS, *,
                     defaults: dict[str, dict] | None = None,
                     source_dir: Path | str | None = None,
                     work_dir: Path | None = None,
                     workers: int = MAX_WORKERS) -> tuple[str, DiagramStats]:
    """Devolve o texto coas imaxes no sitio dos diagramas, e o resumo.

    `defaults` son as opcións dos metadatos, por tipo; as rutas relativas dun
    diagrama parten de `source_dir`; en `work_dir`, que borra quen chama, van os
    ficheiros temporais dos programas, e tamén as imaxes se non hai caché.
    """
    stats = DiagramStats()
    diagrams = _find_diagrams(text, renderers, FORMAT_BY_ENGINE.get(engine, 'pdf'))
    if not diagrams:
        return text, stats
    cache = cache_dir(work_dir)
    directory = Path(source_dir).resolve() if source_dir else None
    for diagram in diagrams:
        stats.add(diagram.renderer.name)

    _find_programs(diagrams, stats)
    for diagram in diagrams:
        if diagram.executable and not diagram.error:
            try:
                _apply_defaults(diagram, (defaults or {}).get(diagram.renderer.name, {}))
                diagram.output = cache / f'{_cache_key(diagram, directory)}.{diagram.fmt}'
            except ValueError as error:
                diagram.error = str(error)
    drawn = _draw([d for d in diagrams if d.output], cache, directory, work_dir, workers, stats)

    parts, position = [], 0
    for diagram in diagrams:
        name = diagram.renderer.name
        if diagram.error:
            stats.errors[name].append(f'diagrama #{diagram.number}: {diagram.error}')
        if diagram.error or not diagram.output:
            continue
        # O primeiro dos iguais conta como novo; os demais aproveitan a súa imaxe
        fresh = diagram.output in drawn
        drawn.discard(diagram.output)
        (stats.new if fresh else stats.cached)[name] += 1
        parts += [text[position:diagram.region.start],
                  _replacement(text, diagram, engine, stats)]
        position = diagram.region.stop
    return ''.join([*parts, text[position:]]), stats


# ── Lectura dos bloques ───────────────────────────────────────

def _find_diagrams(text: str, renderers: Iterable[BaseRenderer],
                   fmt: str) -> list[_Diagram]:
    registry = {language: renderer for renderer in renderers
                for language in renderer.languages}
    found: list[_Diagram] = []
    for region in fences(text):
        renderer = registry.get(code_language(region.info))
        if renderer is None:
            continue
        number = 1 + sum(other.renderer is renderer for other in found)
        diagram = _Diagram(region, renderer, renderer.format_for(fmt), number)
        try:
            diagram.options = _block_options(region.info, renderer)
        except ValueError as error:
            diagram.error = str(error)
        found.append(diagram)
    return found


def _block_options(info: str, renderer: BaseRenderer) -> dict[str, str]:
    """Atributos do bloque: {.dot #id width=50%}, dot {width=50%} ou dot width=50%."""
    braces = re.fullmatch(r'[^\s{]*\s*\{(.*)\}', info)
    tokens = shlex.split(braces.group(1)) if braces else shlex.split(info)[1:]
    options: dict[str, str] = {}
    for token in tokens:
        key, equals, value = token.partition('=')
        if token.startswith('#'):
            options['id'] = token[1:]
        elif equals:
            options[key] = value
        elif renderer.options.get(token) is BOOLEAN:
            options[token] = 'true'
        elif not token.startswith('.'):
            raise ValueError(f'atributo non recoñecido: {token}')
    return options


def _apply_defaults(diagram: _Diagram, defaults: dict) -> None:
    """Completa as opcións coas dos metadatos e compróbaas todas."""
    checked = {}
    for key, value in {**defaults, **diagram.options}.items():
        value = str(value) if key in ('width', 'height', 'id', 'caption') else value
        if key in ('width', 'height'):
            match = _DIMENSION.fullmatch(value)
            if not match or float(match.group(1)) == 0:
                raise ValueError(f'dimensión incorrecta: {key}={value}')
        elif key == 'id':
            if not _IDENTIFIER.fullmatch(value):
                raise ValueError(f'identificador de figura incorrecto: {value}')
        elif key != 'caption':
            value = diagram.renderer.validate_option(key, value)
        checked[key] = value
    diagram.options = checked


# ── Debuxo e caché ────────────────────────────────────────────

def _find_programs(diagrams: list[_Diagram], stats: DiagramStats) -> None:
    """Busca o programa de cada tipo; se falta, avisa unha vez, non por diagrama."""
    for renderer in {diagram.renderer: None for diagram in diagrams}:
        group = [d for d in diagrams if d.renderer is renderer]
        executable = renderer.find_executable()
        if not executable:
            stats.errors[renderer.name].append(renderer.missing_message(len(group)))
            continue
        for diagram in group:
            diagram.executable = executable
        warning = validation_warning(group[0].fmt)
        if warning:
            stats.warnings[renderer.name].append(warning)


def _cache_key(diagram: _Diagram, directory: Path | None) -> str:
    """Identifica o debuxo polo seu contido, as súas opcións e o programa.

    Do programa míranse a ruta, o tamaño e a data: unha actualización que deixe
    igual o lanzador non se detecta.
    """
    renderer, program = diagram.renderer, Path(diagram.executable).resolve()
    try:
        stat = program.stat()
        identity = [str(program), stat.st_size, stat.st_mtime_ns]
    except OSError:
        identity = [str(program)]
    key = [renderer.name, renderer.cache_tag(), identity, diagram.fmt,
           sorted(diagram.render_options.items()), diagram.region.body,
           # O mesmo texto pode citar ficheiros distintos noutro cartafol
           str(directory) if diagram.external else '']
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]


def _draw(diagrams: list[_Diagram], cache: Path, directory: Path | None,
          work_dir: Path | None, workers: int, stats: DiagramStats) -> set[Path]:
    """Debuxa o que non estea na caché. Devolve os ficheiros novos."""
    pending: dict[Path, _Diagram] = {}
    for diagram in diagrams:
        if diagram.output not in pending and not _reuse(diagram, stats):
            pending[diagram.output] = diagram
    if not pending:
        return set()

    with tempfile.TemporaryDirectory(prefix='render-', dir=cache) as temporary:
        def render(diagram: _Diagram) -> tuple[Path, str]:
            result = Path(temporary, diagram.output.stem, f'diagram.{diagram.fmt}')
            result.parent.mkdir()
            context = RenderContext(diagram.fmt, diagram.render_options, directory, work_dir)
            try:
                return result, diagram.renderer.render(
                    diagram.executable, context, diagram.region.body, result)
            except OSError as error:
                return result, str(error)

        errors: dict[Path, str] = {}
        # PyMuPDF non se pode usar desde varios fíos: compróbase aquí
        for diagram, (result, error) in zip(
                pending.values(), parallel(render, pending.values(), workers)):
            try:
                if not error:
                    validate_output(result, diagram.fmt)
                    _store(result, diagram.output)
            except (ValueError, OSError) as problem:
                error = str(problem)
            errors[diagram.output] = error
    for diagram in diagrams:
        diagram.error = errors.get(diagram.output, '')
    prune(cache)
    return {output for output, error in errors.items() if not error}


def _store(result: Path, output: Path) -> None:
    """Pon un debuxo na caché.

    Windows non deixa substituír un ficheiro mentres o le outra conversión que
    acaba de debuxar o mesmo; é cousa dun intre.
    """
    for wait in (.05, .1, .2, .4, .8):
        try:
            os.replace(result, output)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(result, output)


def _reuse(diagram: _Diagram, stats: DiagramStats) -> bool:
    if diagram.external or not diagram.output.is_file():
        return False
    try:
        validate_output(diagram.output, diagram.fmt)
        os.utime(diagram.output)            # prune() retira o que non se usa
    except ValueError as error:
        stats.warnings[diagram.renderer.name].append(
            f'diagrama #{diagram.number}: caché inválida; rexenerando ({error})')
        return False
    except OSError:
        pass
    return True


# ── Imaxe no documento ────────────────────────────────────────

def _replacement(text: str, diagram: _Diagram, engine: str,
                 stats: DiagramStats) -> str:
    """A figura do diagrama, coa sangría do elemento de lista que o conteña."""
    options, region = diagram.options, diagram.region
    width, height = options.get('width'), options.get('height')
    if not width and not height:
        width = width_attr(diagram.output, diagram.fmt, engine,
                           diagram.renderer.font_px_for(diagram.fmt))
    if diagram.fmt == 'pdf' and width and not height:
        warning = pdf_font_warning(diagram.output, width, TEXTWIDTH_PT.get(engine, 472.3))
        if warning:
            stats.warnings[diagram.renderer.name].append(
                f'diagrama #{diagram.number}: {warning}')
    block = figure(diagram.output, engine, width=width, height=height,
                   caption=options.get('caption', ''), identifier=options.get('id', ''))
    if region.indent:
        block = re.sub(r'^(?=.)', region.indent, block, flags=re.MULTILINE)
    if region.start and text[region.start - 1] != '\n':
        block = block.lstrip()              # vai detrás do marcador da lista
    return block
