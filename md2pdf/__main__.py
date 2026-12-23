"""
__main__.py — Punto de entrada CLI para md2pdf.

Uso:
    python -m md2pdf documento.md
    python -m md2pdf documento.md -e docx
    python -m md2pdf documento.md -e html
    md2pdf documento.md           # se o wrapper está en PATH
"""

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from .assets import check_dependencies, find_template
from .batch import convert_all, modification_times, watch
from .config import DEFAULT_ENGINE, ENGINES, OUTPUT_EXTENSIONS, TEMPLATE_NAMES
from .converter import ENGINE_LABELS, ConversionOptions, collect_files
from .diagrams.processor import MAX_WORKERS
from .ims import build_ims_package
from .process import exit_on_signals
from .programs import extend_path

_EPILOG = """\
Exemplos:
  md2pdf apuntes.md                          # LuaLaTeX con template propio (por defecto)
  md2pdf apuntes.md -e docx                  # Word (.docx)
  md2pdf apuntes.md -e html                  # HTML5 autocontido
  md2pdf apuntes.md --print                  # Modo impresión (sen cores)
  md2pdf apuntes.md --serif                  # Modo serif no corpo (ideal para papel)
  md2pdf apuntes.md --night                  # Modo nocturno (paleta sepia)
  md2pdf apuntes.md -o saida.pdf
  md2pdf *.md
  md2pdf docs/ --no-toc -j 4                 # Catro documentos á vez
  md2pdf apuntes.md --titlepage
  md2pdf apuntes.md --watch                  # Recompilar automaticamente ao gardar
  md2pdf apuntes.md --plain                  # Sen TOC, título estilizado nin etiqueta
  md2pdf U1/ --ims U1-moodle.zip             # Paquete IMS para Moodle
"""

# Sen -e, o formato é o da extensión de -o; con .tex sae o LaTeX intermedio
_ENGINE_OF_SUFFIX = {'.pdf': 'lualatex', '.tex': 'lualatex', '.docx': 'docx',
                     '.html': 'html', '.htm': 'html'}

# Opcións que só teñen efecto nalgúns motores
_ENGINES_OF_OPTION = {
    'titlepage': ('lualatex',),
    'inline_pill': ('lualatex',),
    'no_decimal_align': ('lualatex',),
    'template': ('lualatex', 'html'),
    'print_mode': ('lualatex', 'html'),
    'night_mode': ('lualatex', 'html'),
    'serif': ('lualatex', 'html'),
    'no_terminal_blocks': ('lualatex', 'html'),
}


# ── Liña de ordes ─────────────────────────────────────────────

def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('ten que ser 1 ou máis')
    return number


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='md2pdf',
        description='Converter Markdown a PDF/DOCX/HTML con Pandoc e empaquetar '
                    'HTML como IMS para Moodle',
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add = parser.add_argument
    add('inputs', nargs='+', help='Ficheiros .md ou directorios con .md')
    add('-o', '--output',
        help='Nome do ficheiro de saída (só con 1 input); sen -e, a súa '
             'extensión escolle o formato')
    add('-e', '--engine', choices=ENGINES,
        help=f'Motor: lualatex (PDF), docx (Word), html (HTML5). '
             f'Defecto: {DEFAULT_ENGINE}')
    add('-j', '--jobs', type=_positive_int, default=1, metavar='N',
        help='Converter N documentos á vez (defecto: 1). Cada PDF ocupa un '
             'núcleo e uns 500 MB de memoria')
    add('--no-toc', action='store_true', help='Non incluír índice de contidos')
    add('--no-number', action='store_true', help='Non numerar as seccións')
    add('--titlepage', action='store_true',
        help='Incluír portada separada (só lualatex)')
    # O modelo nunca cargou o paquete listings e Pandoc 3.8 marcou a opción
    # como obsoleta: acéptase só para non romper ordes existentes.
    add('--listings', action='store_true', help='Obsoleta: ignórase')
    add('--no-callouts', action='store_true', help='Desactivar callouts')
    add('--no-decimal-align', action='store_true',
        help='LuaLaTeX: non aliñar polo separador decimal as columnas '
             'numéricas das táboas')
    add('--no-terminal-blocks', action='store_true',
        help='Desactivar o fondo diferenciado para bloques de código de terminal')
    add('--no-metadata', action='store_true',
        help='Non cargar metadatos de YAML nin do front matter')
    add('--night', action='store_true', dest='night_mode',
        help='Modo nocturno: paleta cálida sepia (PDF/HTML)')
    add('--print', action='store_true', dest='print_mode',
        help='Modo impresión: ligazóns en negro, sen fondos (PDF/HTML)')
    add('--serif', action='store_true',
        help='Usar fonte serif (Source Serif 4) no corpo do texto '
             '(recomendado para documentos impresos en papel)')
    add('--inline-pill', action='store_true',
        help='Activar fondo suave tipo píldora para o código en liña (experimental)')
    add('--watch', action='store_true',
        help='Vixiar os ficheiros e recompilar os que cambien (polling cada 1s)')
    add('--plain', action='store_true',
        help='Saída simple: sen TOC, sen título estilizado, sen etiqueta de '
             'actividade, sen numeración')
    add('--debug', action='store_true',
        help='Gardar en md2pdf_debug/ os ficheiros intermedios e imprimir o '
             'comando pandoc')
    add('--strict', action='store_true',
        help='Abortar se hai problemas de estrutura no MD, diagramas ou imaxes '
             'SVG que non se poden debuxar ou contido que sae do PDF')
    add('--toc-depth', type=_positive_int, default=3, metavar='N',
        help='Profundidade do TOC (defecto: 3)')
    add('--lang', default='',
        help='Idioma do documento (defecto: o lang dos metadatos, ou gl)')
    add('--paper', default='a4', help='Tamaño de páxina (defecto: a4)')
    add('--highlight', default='auto',
        help='Estilo de resaltado (defecto: auto → drake-jb.theme se existe, '
             'senón pygments)')
    add('--template',
        help='Ruta ao template (auto-detectado por defecto; non aplica a DOCX)')
    add('--timeout', type=float, default=ConversionOptions.timeout, metavar='S',
        help='Segundos como moito por documento; 0, sen límite (defecto: '
             f'{ConversionOptions.timeout:g})')
    add('--ims', metavar='PAQUETE.zip',
        help='Xerar un IMS Content Package para Moodle usando HTML5 autocontido '
             'para cada Markdown')
    add('--ims-title', metavar='TÍTULO',
        help='Título da organización IMS (defecto: nome do ZIP)')
    return parser


def _warn(message: str) -> None:
    print(f'  Aviso: {message}', file=sys.stderr)


def _check_combinations(args: argparse.Namespace,
                        parser: argparse.ArgumentParser) -> None:
    """Rexeita as combinacións sen sentido e avisa das opcións sen efecto."""
    if args.ims:
        if args.output:
            parser.error('-o/--output non se usa con --ims; indica o ZIP no propio --ims')
        if args.watch:
            parser.error('--watch aínda non está dispoñible no modo --ims')
        if args.engine not in (None, 'html'):
            _warn(f'-e {args.engine} non aplica a --ims, que sempre usa HTML5.')
        args.engine = 'html'
    elif args.ims_title:
        parser.error('--ims-title só se pode usar xunto con --ims')
    if args.output:
        suffix = Path(args.output).suffix
        engine = _ENGINE_OF_SUFFIX.get(suffix.lower())
        if suffix and not engine:
            parser.error(f'-o {args.output}: a extensión {suffix} non é a de '
                         f'ningún formato (.pdf, .docx ou .html)')
        if engine and args.engine not in (None, engine):
            parser.error(f'-o {args.output} non corresponde a -e {args.engine}')
        args.engine = engine or args.engine
    args.engine = args.engine or DEFAULT_ENGINE

    if args.listings:
        _warn('--listings está obsoleta e ignórase; o código usa o resaltado de Pandoc.')
    flags = {action.dest: action.option_strings[-1] for action in parser._actions
             if action.option_strings}
    for name, engines in _ENGINES_OF_OPTION.items():
        if getattr(args, name) and args.engine not in engines:
            _warn(f'{flags[name]} non aplica a {ENGINE_LABELS[args.engine]}, ignorado.')
    if args.plain and args.titlepage:
        _warn('--plain é incompatible con --titlepage, --titlepage ignorado.')


def _options_from(args: argparse.Namespace) -> ConversionOptions:
    return ConversionOptions(
        engine=args.engine,
        toc=not args.no_toc,
        toc_depth=args.toc_depth,
        section_numbering='' if args.no_number else '1.1.',
        lang=args.lang,
        papersize=args.paper,
        highlight=args.highlight,
        titlepage=args.titlepage,
        callouts=not args.no_callouts,
        decimal_align=not args.no_decimal_align,
        terminal_blocks=not args.no_terminal_blocks,
        no_metadata=args.no_metadata,
        print_mode=args.print_mode,
        night_mode=args.night_mode,
        serif=args.serif,
        inline_pill=args.inline_pill,
        plain=args.plain,
        strict=args.strict,
        debug=args.debug,
        timeout=args.timeout or None,
    )


def _select_template(args: argparse.Namespace) -> Path | None:
    if args.engine == 'docx':
        return None
    template = Path(args.template) if args.template else find_template(args.engine)
    if template and template.exists():
        return template
    print(f'ERRO: Non se atopa o template: '
          f'{template or TEMPLATE_NAMES[args.engine]}', file=sys.stderr)
    if not template:
        print('  Volve executar install-md2pdf.py.', file=sys.stderr)
    sys.exit(1)

# ── Principal ─────────────────────────────────────────────────

def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    _check_combinations(args, parser)
    check_dependencies(args.engine)
    template = _select_template(args)
    files = collect_files(args.inputs)
    if not files:
        print('ERRO: Non se atoparon ficheiros .md', file=sys.stderr)
        return 1
    if args.output and len(files) > 1:
        parser.error('-o/--output só se pode usar cun único ficheiro de entrada')
    # Varios documentos á vez repártense os fíos dos diagramas
    workers = min(args.jobs, len(files))
    if workers > 1:
        # Python lanza eses procesos con -c, que busca os módulos primeiro no
        # cartafol actual: un random.py que houbese nel executábase.
        os.environ.setdefault('PYTHONSAFEPATH', '1')
    options = replace(_options_from(args), diagram_workers=max(1, MAX_WORKERS // workers))

    print()
    if args.ims:
        success = build_ims_package(files, Path(args.ims), template,
                                    package_title=args.ims_title, options=options,
                                    workers=workers)
        print()
        return 0 if success else 1

    extension = OUTPUT_EXTENSIONS[args.engine]
    jobs = [(source, Path(args.output) if args.output else source.with_suffix(extension),
             template, options) for source in files]
    seen = modification_times(jobs)
    failed = convert_all(jobs, workers)
    if args.watch:
        watch(jobs, workers, seen)
    return 1 if failed else 0


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        # Unha consola que non teña emojis non debe deter a conversión, e nun
        # ficheiro as mensaxes dos dous fluxos teñen que saír en orde.
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace', line_buffering=True)
    exit_on_signals()
    extend_path()
    parser = _build_parser()
    args = parser.parse_args()
    try:
        sys.exit(_run(args, parser))
    except KeyboardInterrupt:
        print('\n  Vixilancia detida.' if args.watch else '\n  Interrompido.')
        sys.exit(0 if args.watch else 130)


if __name__ == '__main__':
    main()
