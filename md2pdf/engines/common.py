"""engines/common.py — Partes da orde de Pandoc comúns aos tres motores."""

from collections.abc import Iterable, Mapping

from ..assets import _find_asset, require_asset
from ..config import _pandoc_highlight_flag


def filter_args(names: Iterable[str]) -> list[str]:
    """Opcións --lua-filter, na orde dada."""
    return [arg for name in names
            for arg in ('--lua-filter', str(require_asset(name)))]


def metadata_args(fields: Mapping[str, object]) -> list[str]:
    """Opcións --metadata dos campos que teñen valor.

    Van como metadatos e non como variables (-V) porque así Pandoc escapa neles
    os caracteres especiais de cada formato.
    """
    args: list[str] = []
    for key, value in fields.items():
        if value is None or value == '':
            continue
        if isinstance(value, bool):
            value = str(value).lower()
        # As palabras clave son unha lista; DOCX só as garda se chegan así
        values = str(value).split(',') if key == 'keywords' else [str(value)]
        for item in values:
            if item.strip():
                args += ['--metadata', f'{key}={item.strip()}']
    return args


def structure_args(toc: bool, toc_depth: int, section_numbering: str) -> list[str]:
    """Índice e numeración das seccións."""
    args = ['--toc', f'--toc-depth={toc_depth}'] if toc else []
    if section_numbering:
        args.append('--number-sections')
    return args


def highlight_args(highlight: str) -> list[str]:
    """Tema de resaltado e sintaxe Javadoc corrixida.

    Sen javadoc.xml, os tiles dos comentarios /** */ saen co estilo de
    comentario no medio de palabras en texto normal.
    """
    args = [f'{_pandoc_highlight_flag()}={highlight}']
    javadoc = _find_asset('javadoc.xml')
    if javadoc:
        args.append(f'--syntax-definition={javadoc}')
    return args
