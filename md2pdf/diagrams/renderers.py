"""Mermaid, D2 e Graphviz a través dos seus programas de liña de ordes."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from ..process import run as run_process
from ..programs import install_commands
from .base import (BOOLEAN, NUMBER, PNG_SCALE, BaseRenderer, RenderContext,
                   run_tool)
from .common import TARGET_FONT_PT
from .vegalite import VegaLiteRenderer

# Source Sans 3 é a sans do documento (cabeceiras das táboas). Graphviz
# (Pango) le «Source Sans 3» como familia «Source Sans» de 3 pt e cae noutra
# fonte; seguida dunha coma lese enteira. En CSS o nome vai entre aspas,
# porque un identificador non pode comezar por díxito.
DOT_FONT = 'Source Sans 3,sans-serif'
CSS_FONT = '"Source Sans 3", sans-serif'


@lru_cache(maxsize=None)
def _mmdc_supports_pdf_fit(executable: str) -> bool:
    """mermaid-cli 12 retirou --pdfFit: o PDF axústase ao diagrama por defecto.

    Pregúntase á axuda unha vez por executable, para non lanzar Chromium nunha
    chamada que vai fallar. Se a axuda non responde, próbase coa opción.
    """
    try:
        result = run_process([executable, '--help'], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return '--pdfFit' in result.stdout + result.stderr


class MermaidRenderer(BaseRenderer):
    name = 'mermaid'
    label = 'Mermaid'
    languages = ('mermaid',)
    executable_names = ('mmdc', 'mmdc.cmd', 'mmdc.exe')
    options = {
        'theme': frozenset({'base', 'dark', 'default', 'forest', 'neutral', 'neo',
                            'neo-dark', 'redux', 'redux-dark', 'redux-color',
                            'redux-dark-color', 'null'}),
        'layout': frozenset({'dagre', 'elk', 'tidy-tree'}),
        'look': frozenset({'classic', 'handDrawn'}),
    }
    render_tag = 'v7'
    external_files = re.compile(r'<img\b|!\[|\bimg\s*:', re.IGNORECASE)

    def render(self, executable: str, context: RenderContext,
               content: str, output_path: Path) -> str:
        directory = output_path.parent
        source = directory / 'diagram.mmd'
        source.write_text(content, encoding='utf-8')
        # Sen isto, Chromium non arranca onde non hai espazos de nomes de usuario
        browser = directory / 'puppeteer-config.json'
        browser.write_text('{"args":["--no-sandbox","--disable-setuid-sandbox"]}',
                           encoding='utf-8')
        config = directory / 'mermaid-config.json'
        config.write_text(json.dumps({
            'fontFamily': CSS_FONT, 'fontSize': 16,
            'themeVariables': {'fontFamily': CSS_FONT, 'fontSize': '16px'},
            **context.options,
        }), encoding='utf-8')

        command = [executable, '-i', str(source), '-o', str(output_path),
                   '-b', 'transparent', '-q',
                   '--puppeteerConfigFile', str(browser), '-c', str(config)]
        if context.output_format == 'png':
            command += ['-s', str(PNG_SCALE)]
        env = {'PUPPETEER_DISABLE_HEADLESS_WARNING': '1'}
        pdf_fit = context.output_format == 'pdf' and _mmdc_supports_pdf_fit(executable)
        error = run_tool(command + ['--pdfFit'] * pdf_fit, context, env=env)
        if pdf_fit and '--pdfFit' in error and 'unknown option' in error:
            # Rede de seguridade se a axuda mentía ou non se puido ler
            error = run_tool(command, context, env=env)
        if 'Could not find' in error and 'puppeteer' in error:
            return ('falta o navegador co que debuxa mmdc. Instálao con: '
                    + ' e '.join(install_commands('mmdc')))
        return f'mmdc {error}' if error else ''


class D2Renderer(BaseRenderer):
    name = 'd2'
    label = 'D2'
    languages = ('d2',)
    executable_names = ('d2', 'd2.exe')
    options = {
        'layout': frozenset({'dagre', 'elk', 'tala'}),
        'theme': NUMBER, 'dark-theme': NUMBER, 'pad': NUMBER, 'sketch': BOOLEAN,
    }
    render_tag = 'v3'
    # Importacións (...@ficheiro, x: @ficheiro) e iconas
    external_files = re.compile(r'(?<!\w)@|\bicon\s*:|<img\b|!\[', re.IGNORECASE)

    def format_for(self, fmt: str) -> str:
        # O seu PDF é unha lámina de 8×8 polgadas, cun PNG no medio e unha raia
        # de cabeceira: o diagrama saía rodeado dun gran espazo en branco.
        return 'png' if fmt == 'pdf' else fmt

    def render(self, executable: str, context: RenderContext,
               content: str, output_path: Path) -> str:
        # A marxe propia de D2 é de 100 px por cada lado
        options = {'theme': '0', 'pad': '5', **context.options}
        command = [executable, *(f'--{key}={options[key]}'
                                 for key in ('theme', 'layout', 'pad', 'dark-theme')
                                 if key in options)]
        if options.get('sketch') in ('true', '1'):
            command.append('--sketch')
        if context.output_format == 'png':
            command.append(f'--scale={PNG_SCALE / 2}')      # 1 xa son 2 px por unidade
        # Pola entrada estándar, as importacións relativas búscanse no cartafol
        # do documento sen ter que escribir nada nel.
        error = run_tool([*command, '-', str(output_path)], context, input=content)
        if 'Playwright' in error:
            return ('esta versión de d2 precisa baixar Playwright para facer PNG; '
                    f'actualízaa: {" e ".join(install_commands("d2"))}')
        return f'd2 {error}' if error else ''


class GraphvizRenderer(BaseRenderer):
    name = 'graphviz'
    label = 'Graphviz'
    languages = ('dot', 'graphviz')
    executable_names = ('dot', 'dot.exe')
    options = {
        'layout': frozenset({'dot', 'neato', 'fdp', 'sfdp', 'circo', 'twopi',
                             'osage', 'patchwork'}),
    }
    render_tag = 'v6'
    external_files = re.compile(r'\b(?:image|imagepath|shapefile|src)\s*=', re.IGNORECASE)

    def font_px_for(self, fmt: str) -> float:
        # Os 12 pt de -Nfontsize son 16 px, pero o viewBox do SVG vai en pt.
        # Debúxase xa ao tamaño final: a escala é 1 e as frechas e as marxes non
        # medran co texto.
        return TARGET_FONT_PT if fmt == 'svg' else super().font_px_for(fmt)

    def render(self, executable: str, context: RenderContext,
               content: str, output_path: Path) -> str:
        source = output_path.with_name('diagram.dot')
        source.write_text(content, encoding='utf-8')
        command = [
            executable, f'-T{context.output_format}', '-Gmargin=0',
            *(f'-{kind}fontname={DOT_FONT}' for kind in 'GNE'),
            # Un só tamaño: a xerarquía, se fai falta, márcase con negra ou cor.
            *(f'-{kind}fontsize={TARGET_FONT_PT}' for kind in 'GNE'),
        ]
        if 'layout' in context.options:
            command.append('-K' + context.options['layout'])
        if context.output_format == 'png':
            command.append(f'-Gdpi={96 * PNG_SCALE}')
        error = run_tool([*command, '-o', str(output_path), str(source)], context)
        if error:
            return f'dot {error}'
        crop = shutil.which('pdfcrop') if context.output_format == 'pdf' else None
        if crop:
            # pdfcrop deixa os seus temporais no cartafol no que se executa
            run_tool([crop, '--margins', '0 0 0 7', str(output_path), str(output_path)],
                     context, cwd=output_path.parent)
        return ''


RENDERERS: tuple[BaseRenderer, ...] = (
    MermaidRenderer(), D2Renderer(), GraphvizRenderer(), VegaLiteRenderer())
