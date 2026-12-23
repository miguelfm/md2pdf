"""
engines/lualatex.py — Comando Pandoc para o motor LuaLaTeX.

Inclúe os fragmentos de LaTeX que dependen dos metadatos: a portada, o rótulo de
actividade e o título. O resto do LaTeX está en ficheiros .tex.
"""

from pathlib import Path

from ..assets import _find_asset, _find_preamble, require_asset
from ..config import _detect_font, _pandoc_template_dirs, _to_polyglossia
from ..markdown import find_heading
from .common import filter_args, highlight_args, metadata_args, structure_args

# Cada filtro agarda o documento tal como o deixan os anteriores. Os que poñen
# LaTeX en bruto dentro do texto van antes de small-table.lua, que converte as
# táboas enteiras: o que non estea resolto daquela pérdese.
FILTERS = (
    'locale.lua',             # en Windows, que lower() non estrague os acentos
    'term-pairs.lua',         # listas «termo: explicación» → definicións
    'raw-html.lua',           # <br> → salto de liña; avisa do HTML que se perde
    'emoji.lua',              # emojis → iconas
    'auto-table-widths.lua',  # ancho das columnas
    'attach.lua',             # [texto](ruta){.attach} → ficheiro dentro do PDF
    'figure-captions.lua',    # pés de figura e táboa, e referencias @fig: @tbl:
    'small-table.lua',        # táboas → LaTeX, coas súas reservas de espazo
    'keep-with-next.lua',     # parágrafo de entrada xunto ao que presenta
    'columns.lua',            # ::: columns; recolle as reservas anteriores
    'callouts.lua',           # ::: tip… → tcolorbox
    'terminal-blocks.lua',    # fondo dos bloques de terminal
    'compact-code.lua',       # bloques .compact
    'keep-code.lua',          # bloques curtos indivisíbeis
    'hl-lines.lua',           # hl="1,3"
    'long-code.lua',          # URL e tokens máis longos ca a liña
)


# ── Utilidades LaTeX ──────────────────────────────────────────

_TEX_SPECIAL = str.maketrans({
    '\\': r'\textbackslash{}',
    '{': r'\{',
    '}': r'\}',
    '$': r'\$',
    '&': r'\&',
    '%': r'\%',
    '#': r'\#',
    '^': r'\textasciicircum{}',
    '_': r'\_',
    '~': r'\textasciitilde{}',
    '\N{NO-BREAK SPACE}': '~',
})


def _tex_escape(text: str) -> str:
    """Escapa caracteres especiais LaTeX nun texto plano."""
    return text.translate(_TEX_SPECIAL)


def _lua_path(name: str) -> str:
    """Ruta dun guión de Lua para LaTeX, ou '' se non está instalado.

    Vai en hexadecimal para que TeX non interprete os seus caracteres.
    """
    script = _find_asset(name)
    return script.resolve().as_posix().encode('utf-8').hex() if script else ''


def output_directory(directory: Path) -> str:
    """Opción de Pandoc para que LaTeX escriba en `directory`, que xa ten que existir."""
    return f'--pdf-engine-opt=-output-directory={directory.as_posix()}'


def _build_toc_width_header() -> str | None:
    """LaTeX que axusta o ancho do índice, coa ruta do seu guión de Lua."""
    header, script = _find_asset('toc-width.tex'), _lua_path('toc-width.lua')
    if not header or not script:
        return None
    return header.read_text(encoding='utf-8').replace('@MD2PDF_TOC_LUA_HEX@', script)


# ── Título e rótulo de actividade ─────────────────────────────

# Antes do índice, cando non hai portada. Sen título non ocupa nada.
TITLE_BLOCK = r"""\makeatletter
\ifx\@title\@empty\else
\begin{center}
  {\LARGE\bfseries\sffamily\color{\toctitlecolor}\@title\par}
\end{center}
\vskip 0.6em
\fi
\makeatother
"""


def _build_activity_label(activity: str, print_mode: bool = False) -> str:
    """LaTeX do rótulo da actividade: o texto centrado entre dúas raias."""
    color = 'black' if print_mode else 'heading-section'
    act = _tex_escape(activity)
    return (
        '\\begin{center}\n'
        f'  \\sbox0{{\\LARGE\\bfseries\\sffamily {act}}}\n'
        # Un rótulo que non cabe nunha liña pártese ao compoñelo;
        # as raias quedan no ancho da liña, non no do rótulo enteiro.
        '  \\ifdim\\wd0>\\linewidth\\sbox0{\\hbox to\\linewidth{}}\\fi\n'
        '  {\\color{heading-section}\\rule{\\wd0}{0.4pt}}\\par\n'
        '  \\vspace{0.35em}\n'
        f'  {{\\LARGE\\bfseries\\sffamily\\color{{{color}}}{act}\\par}}\n'
        '  \\vspace{0.25em}\n'
        '  {\\color{heading-section}\\rule{\\wd0}{0.4pt}}\\par\n'
        '\\end{center}\n'
        '\\vspace{0.3em}\n'
    )


# Reserva antes do rótulo de actividade. O rótulo ocupa unhas seis liñas base
# desde o texto anterior, e a cabeceira que o segue reserva outras oito
# (\section, no preámbulo). Sen a reserva, un rótulo ao pé da páxina quedaba
# só: a cabeceira non collía e pasaba á seguinte. A marca permite que
# keep-with-next.lua e small-table.lua leven as súas reservas por riba del.
ACTIVITY_LABEL_MARK = '% md2pdf:activity-label'
ACTIVITY_LABEL_LINES = 6
SECTION_RESERVE_LINES = 8


def _activity_label_block(act_latex: str, before_section: bool) -> str:
    """Bloque LaTeX en bruto do rótulo, coa súa reserva, para o Markdown."""
    lines = ACTIVITY_LABEL_LINES + (SECTION_RESERVE_LINES if before_section else 0)
    return ('```{=latex}\n' + ACTIVITY_LABEL_MARK + '\n'
            + f'\\Needspace{{{lines}\\baselineskip}}\n'
            + act_latex + '```\n\n')


def insert_activity_label(text: str, activity: str, print_mode: bool = False) -> str:
    """Pon o rótulo antes da primeira sección do Markdown ou, se non hai
    ningunha, ao comezo do corpo."""
    label = _build_activity_label(activity, print_mode)
    section = find_heading(text, 2)
    if section:
        position = section.start
    else:
        title = find_heading(text, 1)
        position = title.stop if title else 0
    before = text[:position]
    if before and not before.endswith('\n\n'):
        before += '\n' if before.endswith('\n') else '\n\n'
    return before + _activity_label_block(label, bool(section)) + text[position:]


# ── Portada ───────────────────────────────────────────────────

def _build_titlepage_snippet(meta: dict, print_mode: bool,
                             night_mode: bool = False) -> str:
    """LaTeX da portada (Opción D: tipografía pura, aliñado á esquerda)."""
    if print_mode:
        c_mod, c_title, c_sub, c_foot = (
            'black!45', 'black', 'black!75', 'black!50')
    elif night_mode:
        c_mod, c_title, c_sub, c_foot = (
            'night-fg', 'night-link', 'night-inline', 'night-fg')
    else:
        c_mod, c_title, c_sub, c_foot = (
            'black!45', 'blue!55!black', 'blue!40!black', 'black!50')

    module, subject, activity, school, author, course = (
        _tex_escape(meta.get(key, ''))
        for key in ('module', 'subject', 'activity', 'school', 'author', 'course'))
    institution = school or author

    lines = ['\\begin{titlepage}', '\\raggedright', '\\vspace*{0.28\\textheight}']
    if module:
        lines += [f'{{\\small\\sffamily\\color{{{c_mod}}}{module}\\par}}',
                  '\\vspace{1.8em}']
    if subject:
        lines.append(
            f'{{\\Huge\\bfseries\\sffamily\\color{{{c_title}}}{subject}\\par}}')
    if activity:
        lines += ['\\vspace{0.6em}',
                  f'{{\\Large\\sffamily\\color{{{c_sub}}}{activity}\\par}}']
    lines.append('\\vfill')
    if institution or course:
        lines.append('\\begin{flushright}')
        if institution:
            lines.append(f'{{\\normalsize\\sffamily {institution}\\par}}')
        if course:
            lines += ['\\vspace{0.3em}',
                      f'{{\\small\\sffamily\\color{{{c_foot}}}{course}\\par}}']
        lines.append('\\end{flushright}')
    lines += ['\\vspace{1.2cm}', '\\end{titlepage}', '']
    return '\n'.join(lines)


# ── Comando principal ─────────────────────────────────────────

def build_lualatex_cmd(
    tmp_path: str,
    output_path: str,
    template: Path,
    toc: bool,
    toc_depth: int,
    section_numbering: str,
    lang: str,
    papersize: str,
    highlight: str,
    *,
    work_dir: Path | str,
    callouts: bool = True,
    titlepage: bool = False,
    plain: bool = False,
    print_mode: bool = False,
    night_mode: bool = False,
    serif: bool = False,
    inline_pill: bool = False,
    toc_auto_width: bool = True,
    meta: dict[str, str] | None = None,
    filter_options: dict[str, str] | None = None,
    **_unused,
) -> list[str]:
    """Constrúe o comando Pandoc para LuaLaTeX con template propio.

    Os fragmentos de LaTeX que precisan un ficheiro escríbense en `work_dir`,
    que borra quen chama.
    """
    meta = meta or {}
    body_font = 'serif' if serif else 'sans'
    link_color = 'black' if print_mode else None
    language = _to_polyglossia(lang)

    # Se o template está nun directorio de Pandoc, usar só o nome base
    template_arg = (template.stem if template.parent in _pandoc_template_dirs()
                    else str(template))

    cmd = [
        'pandoc', tmp_path,
        '-o', output_path,
        '--pdf-engine=lualatex',
        f'--template={template_arg}',
        '-s',
        '--shift-heading-level-by=-1',
        '-V', f'lang={language}',
        '-V', f'lang-code={lang}',
        '-V', 'babel-otherlangs=' + ','.join(
            other for other in ('english', 'spanish') if other != language),
        '-V', f'papersize={papersize}',
        '-V', 'fontsize=13pt',
        '-V', f'mainfont={_detect_font("serif" if serif else "main")}',
        '-V', f'sansfont={_detect_font("sans")}',
        '-V', f'monofont={_detect_font("mono")}',
        '-V', f'bodyfont={body_font}',
        # As métricas das táboas dependen da letra do corpo
        '-M', f'body-font={body_font}',
        '-V', r'mainfontoptions=Numbers=OldStyle,Ligatures=TeX',
        '-V', r'monofontoptions=Scale=0.85,Ligatures=NoCommon',
        '-V', 'geometry=top=14mm,bottom=16mm,left=22mm,right=22mm,footskip=7mm',
        '-V', 'colorlinks=true',
        '-V', 'linkcolor=' + (link_color or 'blue!60!black'),
        '-V', 'urlcolor=' + (link_color or 'blue!70!black'),
    ]
    if Path(output_path).suffix.lower() != '.tex':
        # Un .tex pode cambiar entre unha compilación e a seguinte
        cmd += ['-V', f'passes-lua={_lua_path("latex-passes.lua")}']

    def include(option: str, name: str, content: str) -> None:
        path = Path(work_dir) / name
        path.write_text(content, encoding='utf-8')
        cmd.extend([option, str(path)])

    # Preámbulo e, despois, os modos, que sobrescriben as súas definicións
    preamble = _find_preamble()
    if preamble:
        cmd += ['-H', str(preamble)]
    if print_mode:
        cmd += ['-H', str(require_asset('md2pdf-print.tex'))]
    if night_mode:
        cmd += ['-H', str(require_asset('md2pdf-night.tex'))]
    if inline_pill:
        include('-H', 'inline-pill.tex', '\\mdpdfinlinepilltrue\n')

    if titlepage:
        include('-B', 'titlepage.tex',
                _build_titlepage_snippet(meta, print_mode, night_mode))
    elif not plain:
        include('-B', 'title.tex', TITLE_BLOCK)

    if toc:
        # O índice vai en páxina propia. Todo o que precede á primeira sección
        # numérase en romanos, e a primeira sección empeza no 1.
        cmd += ['-V', 'toc-own-page=true', '-V', 'toc-roman=true']
        toc_header = _build_toc_width_header() if toc_auto_width else None
        if toc_header:
            include('-H', 'toc-width.tex', toc_header)

    cmd += highlight_args(highlight)
    cmd += structure_args(toc, toc_depth, section_numbering)
    cmd += filter_args(name for name in FILTERS
                       if callouts or name != 'callouts.lua')
    cmd += metadata_args(filter_options or {})
    cmd += metadata_args({key: meta.get(key)
                          for key in ('title', 'author', 'subject', 'keywords')})
    return cmd
