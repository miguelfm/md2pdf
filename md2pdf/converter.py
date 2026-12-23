"""
converter.py — Conversión dun ficheiro Markdown a PDF, DOCX ou HTML.

convert_one() encadea os pasos: lectura e validación, metadatos, limpeza do
Markdown, diagramas, orde de Pandoc e comprobación da saída. Todo o que se xera
polo camiño vai nun cartafol temporal que se borra ao rematar, tamén se a
conversión falla ou se interrompe.
"""

import glob
import itertools
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import aux_files, svg
from .assets import MissingAssetError, resolve_highlight
from .config import OUTPUT_EXTENSIONS
from .diagrams import DiagramStats, process_diagrams
from .diagrams.common import FORMAT_BY_ENGINE
from .diagrams.processor import MAX_WORKERS
from .diagrams.renderers import RENDERERS
from .diagrams.settings import load_diagram_defaults
from .engines import build_docx_cmd, build_html_cmd, build_lualatex_cmd
from .engines.lualatex import insert_activity_label, output_directory
from .html_validation import validate_html
from .lint import lint_md
from .markdown import find_heading, headings, read_text
from .metadata import filter_options, flag, load_metadata
from .preprocess import preprocess_md
from .process import run as run_process

MARKDOWN_SUFFIXES = frozenset({'.md', '.markdown'})
ENGINE_LABELS = {'lualatex': 'LuaLaTeX', 'docx': 'DOCX', 'html': 'HTML5'}
DIAGRAM_LABELS = {renderer.name: renderer.label for renderer in RENDERERS}
# Marca que deixa md2pdf-preamble.tex por cada páxina da que sae contido
OVERFLOW_MARK = re.compile(r'MD2PDF_OVERFLOW (\S+)\.')
# As palabras que engade md2pdf (Figura, Táboa, Índice) non son as de Pandoc
PANDOC_WORDS = re.compile('Could not load translations|has no translation defined')


@dataclass(frozen=True)
class ConversionOptions:
    """Opcións dunha conversión. Son as mesmas para a liña de ordes, --ims e
    convert_one(): unha opción nova só hai que engadila aquí."""
    engine: str = 'lualatex'
    toc: bool = True
    toc_depth: int = 3
    section_numbering: str = '1.1.'
    lang: str = ''                      # sen indicar: o dos metadatos, ou gl
    papersize: str = 'a4'
    highlight: str = 'auto'
    titlepage: bool = False
    callouts: bool = True
    decimal_align: bool = True
    terminal_blocks: bool = True
    no_metadata: bool = False
    print_mode: bool = False
    night_mode: bool = False
    serif: bool = False
    inline_pill: bool = False
    plain: bool = False
    strict: bool = False
    debug: bool = False
    timeout: float | None = 600.0      # segundos de Pandoc; None, sen límite
    diagram_workers: int = MAX_WORKERS  # diagramas que se debuxan á vez


class ConversionError(Exception):
    """A conversión non pode seguir; a mensaxe é para quen usa o programa."""


class PandocTimeout(ConversionError):
    """Venceu o prazo de --timeout."""


# ── Ficheiros de entrada ──────────────────────────────────────

def _natural_key(path: Path) -> list:
    """Orde natural: «U1A2» vai antes que «U1A10» (a alfabética poñíaos ao revés)."""
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r'(\d+)', path.name)]


def _expand(name: str) -> list[Path]:
    """Os ficheiros de «*.md»: en Windows, o terminal pásao sen substituír."""
    path = Path(name)
    if not re.search('[*?]', name) or path.exists():
        return [path]
    found = glob.glob(name.replace('[', '[[]'))
    return sorted(map(Path, found), key=_natural_key) or [path]


def collect_files(paths: list[str]) -> list[Path]:
    """Recolle os ficheiros Markdown das rutas dadas (ficheiros ou directorios)."""
    files: list[Path] = []
    for path in itertools.chain.from_iterable(map(_expand, paths)):
        if path.is_dir():
            files.extend(sorted(
                (child for child in path.iterdir()
                 if child.suffix.lower() in MARKDOWN_SUFFIXES and child.is_file()),
                key=_natural_key))
        elif not path.is_file():
            print(f'  Aviso: {path} non existe, ignorado.', file=sys.stderr)
        elif path.suffix.lower() in MARKDOWN_SUFFIXES:
            files.append(path)
        else:
            print(f'  Aviso: {path.name} non é un ficheiro .md, ignorado.',
                  file=sys.stderr)
    return list(dict.fromkeys(files))


# ── Mensaxes ──────────────────────────────────────────────────

def _format_size(size: int) -> str:
    """Formatea un tamaño en bytes a cadea lexible."""
    if size < 1024:
        return f'{size} B'
    if size < 1024 * 1024:
        return f'{size / 1024:.0f} KB'
    return f'{size / (1024 * 1024):.1f} MB'


def _pandoc_errors(stderr: str, engine: str) -> list[str]:
    """O que lle interesa a quen escribe do stderr dunha conversión fallida."""
    # error('attach.lua: ...') nun filtro noso: abonda coa mensaxe
    own = re.search(r'^.*\.lua:\d+: [\w-]+\.lua: (.+)$', stderr, re.M)
    if own:
        return [own.group(1)]
    if engine == 'lualatex':
        return _extract_latex_errors(stderr)[:25]
    return stderr.strip().splitlines()[:15]


def _extract_latex_errors(stderr: str) -> list[str]:
    """
    Extrae as mensaxes de erro relevantes do stderr de LuaLaTeX.
    Inclúe liñas de contexto (l.NNN comando) tras cada !.
    """
    # Pandoc escríbea sempre; sen a causa non di nada
    lines    = [line for line in stderr.splitlines() if line != 'Error producing PDF.']
    relevant = []
    for i, line in enumerate(lines):
        if (line.startswith('!') or 'Error' in line or 'error' in line
                or 'not found' in line or 'Missing' in line):
            relevant.append(line)
            # Liñas de contexto: l.NNN e a seguinte
            for j in (i + 1, i + 2):
                if j < len(lines) and lines[j].strip():
                    relevant.append('    ' + lines[j])
    return relevant or lines[-20:]


def _pandoc_warnings(stderr: str) -> list[str]:
    """Avisos [WARNING] de Pandoc, sen repetir e na orde en que aparecen."""
    warnings: list[str] = []
    for line in stderr.splitlines():
        if line.startswith('[WARNING]') and not (
                OVERFLOW_MARK.search(line) or PANDOC_WORDS.search(line)):
            text = line.removeprefix('[WARNING]').strip()
            # Os dos nosos filtros traen diante a liña do guión de Lua
            text = re.sub(r'^Scripting warning at \S+ line \d+ column \d+:\s*', '', text)
            if text not in warnings:
                warnings.append(text)
    return warnings


def _report_warnings(stderr: str) -> None:
    # Sen isto, os avisos de Pandoc (opcións obsoletas, recursos que non
    # atopa...) perdíanse cando a conversión remataba ben.
    warnings = _pandoc_warnings(stderr)
    for warning in warnings[:10]:
        print(f'    ⚠  Pandoc: {warning}', file=sys.stderr)
    if len(warnings) > 10:
        print(f'    ⚠  Pandoc: {len(warnings) - 10} avisos máis', file=sys.stderr)


def _check_overflow(stderr: str, strict: bool) -> None:
    """Avisa das páxinas do PDF nas que se perde contido fóra do papel."""
    pages = list(dict.fromkeys(OVERFLOW_MARK.findall(stderr)))
    if not pages:
        return
    where = f'na páxina {pages[0]}'
    if len(pages) > 1:
        where = f'nas páxinas {", ".join(pages[:-1])} e {pages[-1]}'
    print(f'    ⚠  PDF: {where} hai contido que sae do papel: algo que non se '
          f'pode partir (unha fila de táboa, un grupo de columnas, unha '
          f'fórmula…) non cabe.', file=sys.stderr)
    if strict:
        raise ConversionError('--strict: hai contido que sae do papel')


def _report_diagrams(stats: DiagramStats) -> None:
    """Resumo do procesado de cada tipo de diagrama."""
    for name, errors in stats.errors.items():
        label = DIAGRAM_LABELS[name]
        new, cached = stats.new[name], stats.cached[name]
        if new + cached:
            word = ('diagrama procesado' if new + cached == 1
                    else 'diagramas procesados')
            detail = ''
            if new and cached:
                detail = f' ({new} {"novo" if new == 1 else "novos"}, {cached} da caché)'
            elif cached:
                detail = ' (todos da caché)'
            print(f'    📊 {label}: {new + cached} {word}{detail}')
        for message in errors + stats.warnings.get(name, []):
            print(f'    ⚠  {label}: {message}', file=sys.stderr)


def _print_debug(cmd: list[str], source: Path, markdown: Path) -> None:
    """Orde de Pandoc e copia dos fragmentos de LaTeX, para --debug."""
    print('\n  [DEBUG] Comando pandoc:')
    print('  ' + ' '.join(shlex.quote(arg) for arg in cmd))
    directory = source.parent / 'md2pdf_debug'
    directory.mkdir(exist_ok=True)
    for option, value in zip(cmd, cmd[1:]):
        if option in ('-H', '-B', '-A') and Path(value).is_file():
            copy = directory / Path(value).name
            shutil.copyfile(value, copy)
            print(f'  [DEBUG] {option} → {copy}')
    shutil.copyfile(markdown, directory / f'{source.stem}.preprocesado.md')
    print()


# ── Pasos da conversión ───────────────────────────────────────

def _check_structure(text: str, name: str, strict: bool) -> None:
    issues = lint_md(text)
    if not issues:
        return
    label = '✗ ERRO' if strict else '⚠  Aviso'
    print(f'  {label}: {len(issues)} problema(s) detectado(s) en {name}:',
          file=sys.stderr)
    for issue in issues:
        print(f'    • {issue}', file=sys.stderr)
    if strict:
        raise ConversionError('--strict: corrixe os problemas e volve a tentar')


def _apply_metadata(options: ConversionOptions,
                    meta: dict[str, str]) -> ConversionOptions:
    """Opcións que tamén se poden pór nos metadatos do documento."""
    return replace(
        options,
        serif=options.serif or bool(flag(meta, 'serif')) or any(
            meta.get(key, '').lower() == 'serif' for key in ('body-font', 'font-body')),
        inline_pill=options.inline_pill or bool(flag(meta, 'inline-pill')),
        decimal_align=options.decimal_align and flag(meta, 'decimal-align') is not False,
        terminal_blocks=options.terminal_blocks and
        flag(meta, 'terminal-blocks', 'terminal-style') is not False,
    )


def _run_pandoc(cmd: list[str], source: Path, work_dir: Path,
                options: ConversionOptions) -> str:
    """Executa Pandoc no cartafol do documento e devolve o seu stderr."""
    try:
        result = run_process(cmd, cwd=source.parent, temp_dir=work_dir,
                             timeout=options.timeout)
    except subprocess.TimeoutExpired:
        raise PandocTimeout(
            f'Pandoc non rematou en {options.timeout:g} segundos '
            f'(--timeout cambia o límite)') from None
    except OSError as error:
        raise ConversionError(f'non se pode executar Pandoc: {error}') from error
    stderr = result.stderr or ''
    if result.returncode:
        # Sen mensaxes, por exemplo, se o sistema o matou por falta de memoria
        lines = (_pandoc_errors(stderr, options.engine)
                 or [f'rematou co código {result.returncode}'])
        raise ConversionError('\n'.join(
            [f'Pandoc non puido converter {source.name}:', *lines]))
    return stderr


def _run_latex(cmd: list[str], source: Path, work_dir: Path,
               options: ConversionOptions) -> str:
    """Executa Pandoc para facer un PDF e devolve o seu stderr.

    Cos auxiliares da conversión anterior adoita abondar unha pasada de LaTeX. Se
    con eles falla, ou non chega ao PDF definitivo, bórranse e faise desde cero.
    """
    directory = work_dir / 'latex-anterior'
    directory.mkdir()
    if aux_files.restore(source, directory):
        try:
            stderr = _run_pandoc([*cmd, output_directory(directory)],
                                 source, work_dir, options)
            if aux_files.is_final(directory):
                aux_files.save(source, directory)
                return stderr
        except PandocTimeout:
            aux_files.discard(source)
            raise
        except ConversionError:
            pass
        aux_files.discard(source)
    return _run_with_stable_toc(cmd, source, work_dir, options)


def _run_with_stable_toc(cmd: list[str], source: Path, work_dir: Path,
                         options: ConversionOptions) -> str:
    """Executa Pandoc e, se o índice non estabiliza, repite co ancho fixo."""
    directory = work_dir / 'latex'
    directory.mkdir()
    stderr = _run_pandoc([*cmd, output_directory(directory)], source, work_dir, options)
    if 'MD2PDF_TOC_UNSTABLE' not in stderr:
        aux_files.save(source, directory)
        return stderr
    print('    ⚠ O índice non estabilizou: repítese co ancho de referencia.',
          file=sys.stderr)
    # Mantense a comprobación final das referencias e desactívase só o axuste.
    fixed_width = work_dir / 'toc-fixed-width.tex'
    fixed_width.write_text('\\mdpdfTocAutofalse\n', encoding='utf-8')
    stderr = _run_pandoc([*cmd, '-H', str(fixed_width)], source, work_dir, options)
    if 'MD2PDF_TOC_UNSTABLE' in stderr:
        raise ConversionError('o índice non estabiliza as referencias, mesmo co '
                              'ancho fixo')
    return stderr


def _publish(result: Path, output: Path) -> None:
    """Leva o documento ao seu destino."""
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(result, output)
    except PermissionError as error:
        raise ConversionError(f'non se pode escribir {output}: ¿está aberto '
                              f'noutro programa?') from error
    except OSError as error:
        raise ConversionError(f'non se pode escribir {output}: '
                              f'{error.strerror}') from error


def convert_one(input_path: Path, output_path: Path, template: Path | None,
                options: ConversionOptions | None = None, **overrides) -> bool:
    """Converte un ficheiro Markdown. Devolve True se ten éxito.

    As opcións van nun ConversionOptions, como argumentos soltos co nome dos
    seus campos (engine='html', toc=False…) ou das dúas maneiras.
    """
    options = replace(options or ConversionOptions(), **overrides)
    if options.plain:
        options = replace(options, toc=False, section_numbering='', titlepage=False)
    try:
        # Pandoc execútase no cartafol do documento: unha ruta relativa
        # apuntaría a outro sitio.
        _convert(Path(input_path).absolute(), Path(output_path).absolute(),
                 template and Path(template).absolute(), options)
        return True
    except (ConversionError, MissingAssetError) as error:
        message = str(error)
    except OSError as error:            # sen permiso, disco cheo…
        message = (f'{error.strerror}: {error.filename}' if error.filename
                   else str(error))
    first, *rest = message.splitlines()
    print(f'  ✗ ERRO: {first}', file=sys.stderr)
    for line in rest:
        print(f'    {line}', file=sys.stderr)
    return False


def _convert(source: Path, output: Path, template: Path | None,
             options: ConversionOptions) -> None:
    engine = options.engine
    options = replace(options, highlight=resolve_highlight(options.highlight))
    details = [ENGINE_LABELS.get(engine, engine)]
    if engine != 'docx':
        details.append(Path(options.highlight).stem
                       + (' 🖨 impresión' if options.print_mode else ''))
    print(f'  📄 {source.name} → {output.name}  [{", ".join(details)}]')

    meta: dict[str, str] = {}
    diagram_defaults: dict[str, dict] = {}
    try:
        text = read_text(source)
        _check_structure(text, source.name, options.strict)
        if not options.no_metadata:
            meta, meta_file = load_metadata(source, text)
            if meta_file:
                print(f'    📋 Metadatos: {meta_file.name}')
            diagram_defaults = load_diagram_defaults(text, meta_file)
    except ValueError as error:
        raise ConversionError(str(error)) from error
    options = _apply_metadata(options, meta)
    options = replace(options, lang=options.lang or meta.get('lang') or 'gl')

    processed = preprocess_md(text, engine, callouts=options.callouts)
    _check_title(processed, source.name, meta, options)

    with tempfile.TemporaryDirectory(prefix='md2pdf-', ignore_cleanup_errors=True) as directory:
        # A ruta real: as curtas de Windows (USUARI~1) dan problemas a LaTeX
        work_dir = Path(directory).resolve()
        processed, stats = process_diagrams(
            processed, engine, defaults=diagram_defaults, source_dir=source.parent,
            work_dir=work_dir, workers=options.diagram_workers)
        _report_diagrams(stats)
        diagram_failed = any(stats.errors.values())
        if options.strict and diagram_failed:
            raise ConversionError('--strict: fallou a integración de gráficos')

        result = _build(processed, source, work_dir, template, options, meta,
                        output.suffix or OUTPUT_EXTENSIONS[engine])
        if engine == 'html':
            _check_html(result, options.strict)
        _publish(result, output)

    print(f'  ✓ Xerado: {output.name} ({_format_size(output.stat().st_size)})')
    if diagram_failed:
        print('  ⚠ Documento xerado con gráficos sen renderizar; revisa os avisos '
              'ou usa --strict para impedir esta saída.', file=sys.stderr)


def _check_title(processed: str, name: str, meta: dict[str, str],
                 options: ConversionOptions) -> None:
    if options.engine != 'lualatex' or meta.get('title') or find_heading(processed, 1):
        return
    if options.titlepage:
        raise ConversionError('non se pode xerar portada sen título: engade un '
                              '# Título ou title: no front matter')
    print(f'  ⚠  Aviso: non se detectou título en {name} (engade un '
          f'# Título ou title: no front matter)', file=sys.stderr)


def _build(processed: str, source: Path, work_dir: Path, template: Path | None,
           options: ConversionOptions, meta: dict[str, str], suffix: str) -> Path:
    """Chama a Pandoc e devolve o documento, que queda no cartafol temporal."""
    # Un índice sen entradas deixaba unha páxina en branco
    toc = options.toc and any(2 <= heading.level <= options.toc_depth + 1
                              for heading in headings(processed))
    if options.engine == 'lualatex' and meta.get('activity') and not options.plain:
        processed = insert_activity_label(processed, meta['activity'], options.print_mode)

    # Sen título, Pandoc pon o nome do ficheiro no <title> do HTML
    markdown = work_dir / f'{source.stem}.md'
    markdown.write_text(processed, encoding='utf-8')
    result = work_dir / f'saida{suffix}'

    build = {'lualatex': build_lualatex_cmd, 'docx': build_docx_cmd,
             'html': build_html_cmd}[options.engine]
    document, reading = _convert_svg_images(markdown, source, work_dir, options)
    cmd = build(**{
        **asdict(options),
        'tmp_path': str(document),
        'output_path': str(result),
        'template': template,
        'toc': toc,
        'toc_auto_width': flag(meta, 'toc-auto-width') is not False,
        'meta': meta,
        'filter_options': filter_options(options, meta),
        'source_dir': str(source.parent),
        'work_dir': work_dir,
    })
    if options.debug:
        _print_debug(cmd, source, markdown)
    # Desde LuaLaTeX tamén se pode exportar o .tex, que Pandoc non compila
    run = (_run_latex if options.engine == 'lualatex' and suffix.lower() == '.pdf'
           else _run_pandoc)
    stderr = run(cmd, source, work_dir, options)
    _report_warnings(reading + stderr)
    _check_overflow(stderr, options.strict)
    return result


def _convert_svg_images(markdown: Path, source: Path, work_dir: Path,
                        options: ConversionOptions) -> tuple[Path, str]:
    """O documento que hai que pasarlle a Pandoc, e o que avisou ao lelo.

    Se ten imaxes SVG, é a súa árbore en JSON, coas imaxes xa en PDF ou PNG. HTML
    leva os SVG tal cal.
    """
    fmt = FORMAT_BY_ENGINE[options.engine]
    if fmt == 'svg' or not svg.may_have_images(markdown.read_text(encoding='utf-8')):
        return markdown, ''
    tree = markdown.with_suffix('.json')
    stderr = _run_pandoc(['pandoc', str(markdown), '-s', '-o', str(tree)],
                         source, work_dir, options)
    changed, warnings = svg.convert_images(tree, fmt, source_dir=source.parent,
                                           work_dir=work_dir, workers=options.diagram_workers)
    for warning in warnings:
        print(f'    ⚠  SVG: {warning}', file=sys.stderr)
    if warnings and options.strict:
        raise ConversionError('--strict: fallou a conversión das imaxes SVG')
    return (tree, stderr) if changed else (markdown, '')


def _check_html(result: Path, strict: bool) -> None:
    issues = validate_html(result)
    for issue in issues:
        print(f'    ⚠  HTML: {issue}', file=sys.stderr)
    if issues and strict:
        raise ConversionError('--strict: a saída HTML non pasa a validación '
                              'estrutural e de accesibilidade')
