"""engines/docx.py — Comando Pandoc para saída DOCX (Word)."""

from ..assets import _find_asset
from .common import filter_args, highlight_args, metadata_args, structure_args

FILTERS = (
    'locale.lua',             # en Windows, que lower() non estrague os acentos
    'term-pairs.lua',         # listas «termo: explicación» → definicións
    'raw-html.lua',           # <br> → salto de liña; avisa do HTML que se perde
    'figure-captions.lua',    # numeración e referencias @fig: @tbl:
    'callouts-docx.lua',      # ::: tip… → parágrafo con etiqueta
    'auto-table-widths.lua',  # ancho das columnas
    'attach.lua',             # os adxuntos quedan como ligazóns
)


def build_docx_cmd(
    tmp_path: str,
    output_path: str,
    toc: bool,
    toc_depth: int,
    section_numbering: str,
    lang: str,
    highlight: str = 'pygments',
    *,
    callouts: bool = True,
    meta: dict[str, str] | None = None,
    filter_options: dict[str, str] | None = None,
    **_unused,
) -> list[str]:
    """Constrúe o comando Pandoc para saída DOCX (Word)."""
    meta = meta or {}
    cmd = [
        'pandoc', tmp_path,
        '-o', output_path,
        '-s',
        '--shift-heading-level-by=-1',
    ]
    reference = _find_asset('reference.docx')
    if reference:
        cmd += ['--reference-doc', str(reference)]
    cmd += highlight_args(highlight)
    cmd += structure_args(toc, toc_depth, section_numbering)
    cmd += filter_args(name for name in FILTERS
                       if callouts or name != 'callouts-docx.lua')
    cmd += metadata_args(filter_options or {})
    # O idioma decide o corrector ortográfico que usa Word
    # Sen toc-title, Pandoc pon en inglés o título do índice: non o ten en galego
    cmd += metadata_args({'lang': lang, 'toc-title': 'Índice', **{
        key: meta.get(key) for key in ('title', 'author', 'subject', 'keywords')}})
    return cmd
