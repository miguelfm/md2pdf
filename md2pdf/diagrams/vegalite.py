"""Vega-Lite con vl-convert-python, noutro proceso para poder limitar o tempo."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

from .base import PNG_SCALE, BaseRenderer, RenderContext, run_tool


class VegaLiteRenderer(BaseRenderer):
    name = 'vega-lite'
    label = 'Vega-Lite'
    languages = ('vega-lite', 'vegalite')
    options = {
        'theme': frozenset({'carbong10', 'carbong100', 'carbong90', 'carbonwhite',
                            'dark', 'excel', 'fivethirtyeight', 'ggplot2',
                            'googlecharts', 'latimes', 'powerbi', 'quartz',
                            'urbaninstitute', 'vox', 'default', 'none'}),
    }
    font_px = 10.0
    render_tag = 'v4'

    def find_executable(self) -> str | None:
        return sys.executable if importlib.util.find_spec('vl_convert') else None

    def missing(self) -> str:
        return ('falta a biblioteca vl-convert-python; instálaa install-md2pdf.py, '
                'ou pip no Python de md2pdf')

    def cache_tag(self) -> str:
        try:
            return f'{self.render_tag}:{importlib.metadata.version("vl-convert-python")}'
        except importlib.metadata.PackageNotFoundError:
            return self.render_tag

    def render(self, executable: str, context: RenderContext,
               content: str, output_path: Path) -> str:
        try:
            spec = json.loads(content)
            validate_spec(spec)
        except (ValueError, RecursionError) as error:
            return str(error)
        source = output_path.with_name('diagram.vl.json')
        source.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')
        worker = Path(__file__).with_name('vegalite_worker.py')
        error = run_tool([executable, str(worker), str(source), str(output_path),
                          context.output_format, context.options.get('theme', 'default'),
                          str(PNG_SCALE)], context)
        return f'vl-convert {error}' if error else ''


def validate_spec(spec: object) -> None:
    """A especificación ten que ser autocontida: sen ficheiros nin rede.

    $schema é unha etiqueta; non se descarga.
    """
    if not isinstance(spec, dict):
        raise ValueError('a especificación debe ser un obxecto JSON')

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {'url', 'href'}:
                    raise ValueError('usa datos inline (data.values/datasets); '
                                     'url e href non están admitidos')
                if key == 'mark' and (child == 'image' or
                        isinstance(child, dict) and child.get('type') == 'image'):
                    raise ValueError('as marcas image non están admitidas')
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(spec)
