"""engines/html.py — Comando Pandoc para saída HTML5 autocontida."""

from html import escape
from pathlib import Path

from ..assets import require_asset
from ..config import _pandoc_math_flag
from .common import filter_args, highlight_args, metadata_args, structure_args

FILTERS = (
    'locale.lua',             # en Windows, que lower() non estrague os acentos
    'term-pairs.lua',         # listas «termo: explicación» → definicións
    'raw-html.lua',           # avisa das etiquetas que non son HTML
    'figure-captions.lua',    # numeración e referencias @fig: @tbl:
    'terminal-blocks.lua',    # clase dos bloques de terminal
    'compact-code.lua',       # clase dos bloques .compact
    'attach.lua',             # ligazóns ao ficheiro con download
    'html.lua',               # callouts, táboas e accesibilidade
)


def build_html_cmd(
    tmp_path: str,
    output_path: str,
    template: Path,
    toc: bool,
    toc_depth: int,
    section_numbering: str,
    lang: str,
    highlight: str,
    *,
    callouts: bool = True,
    plain: bool = False,
    print_mode: bool = False,
    night_mode: bool = False,
    serif: bool = False,
    source_dir: str | None = None,
    meta: dict[str, str] | None = None,
    filter_options: dict[str, str] | None = None,
    **_unused,
) -> list[str]:
    """Constrúe o comando Pandoc para un HTML5 autocontido e responsive."""
    meta = meta or {}
    cmd = [
        'pandoc', tmp_path,
        '-o', output_path,
        '--to=html5',
        '--standalone',
        '--embed-resources',
        '--section-divs',
        '--shift-heading-level-by=-1',
        _pandoc_math_flag('mathml'),
        f'--template={template}',
        '-V', f'lang={lang}',
        '--css', str(require_asset('md2pdf.css')),
    ]
    if source_dir:
        cmd.append(f'--resource-path={source_dir}')
    # Variables de presentación que usan o template e o CSS
    for name, active in (('print-mode', print_mode), ('night-mode', night_mode),
                         ('plain-mode', plain), ('serif-mode', serif)):
        if active:
            cmd += ['-V', f'{name}=true']
    cmd += highlight_args(highlight)
    cmd += structure_args(toc, toc_depth, section_numbering)
    cmd += filter_args(FILTERS)
    cmd += metadata_args({
        # html.lua respecta así --no-callouts
        'md2pdf-callouts': callouts,
        **(filter_options or {}),
        **{key: meta.get(key) for key in
           ('title', 'author', 'keywords', 'subject', 'activity')},
    })
    # Van dentro de atributos, onde Pandoc non escapa as comiñas
    for key in ('keywords', 'subject'):
        if meta.get(key):
            cmd += ['-V', f'{key}-meta={escape(meta[key])}']
    return cmd
