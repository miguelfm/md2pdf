"""O que ten que ofrecer cada tipo de diagrama.

Un renderizador novo declara as linguaxes do bloque, os programas que precisa e
as opcións que admite, implementa render() e engádese a RENDERERS (renderers.py).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ..process import run as run_process
from ..programs import missing_program

BOOLEAN = frozenset({'true', 'false', '1', '0'})
NUMBER = re.compile(r'\d{1,4}')

# Os PNG debúxanse ao triplo: á resolución de pantalla saían borrosos en papel
PNG_SCALE = 3


@dataclass(frozen=True)
class RenderContext:
    """Condicións nas que se debuxa un diagrama."""
    output_format: str
    options: Mapping[str, str] = field(default_factory=dict)
    source_dir: Path | None = None          # de onde parten as rutas relativas
    temp_dir: Path | None = None            # para os temporais dos programas
    timeout: int = 60


class BaseRenderer:
    """Comportamento común; cada tipo de diagrama cambia o que precise."""
    name = ''
    label = ''
    languages: tuple[str, ...] = ()
    executable_names: tuple[str, ...] = ()

    # Opcións propias e valores que admiten: un conxunto de nomes, NUMBER ou
    # BOOLEAN. As BOOLEAN poden ir soas no bloque: {.d2 sketch}.
    options: Mapping[str, frozenset[str] | re.Pattern] = {}

    # Tamaño da letra que debuxa o programa, en px. Só se usa se non se pode
    # medir na saída.
    font_px = 16.0

    # Hai que cambialo cando cambia o resultado de render(): invalida a caché.
    render_tag = 'v1'

    # Ficheiros que cita o bloque: poden cambiar sen que cambie o seu texto,
    # así que eses diagramas debúxanse sempre.
    external_files: re.Pattern | None = None

    def find_executable(self) -> str | None:
        return next(filter(None, map(shutil.which, self.executable_names)), None)

    def missing_message(self, count: int) -> str:
        what = 'un diagrama' if count == 1 else f'{count} diagramas'
        return f'{what} sen debuxar: {self.missing()}'

    def missing(self) -> str:
        """Que falta para poder debuxar e como se instala."""
        return missing_program(self.executable_names[0])

    def cache_tag(self) -> str:
        return self.render_tag

    def format_for(self, fmt: str) -> str:
        """Formato no que debuxar cando o documento prefire `fmt`."""
        return fmt

    def font_px_for(self, fmt: str) -> float:
        """Tamaño da letra nas unidades de natural_size_px()."""
        return self.font_px * (PNG_SCALE if fmt == 'png' else 1)

    def uses_external_files(self, content: str) -> bool:
        return bool(self.external_files and self.external_files.search(content))

    def validate_option(self, key: str, value: object) -> str:
        """Devolve o valor como texto; lanza ValueError se non se admite."""
        if key not in self.options:
            raise ValueError(f'opción non admitida para {self.name}: {key}')
        allowed, text = self.options[key], str(value)
        if allowed is NUMBER:
            if not NUMBER.fullmatch(text):
                raise ValueError(f'{key}={text}: ten que ser un número enteiro')
            return text
        if allowed is BOOLEAN:
            text = text.lower()
        if text not in allowed:
            raise ValueError(f'{key}={text}: valor non admitido; '
                             f'usa {", ".join(sorted(allowed))}')
        return text

    def render(self, executable: str, context: RenderContext,
               content: str, output_path: Path) -> str:
        """Debuxa `content` en `output_path`. Devolve '' ou a mensaxe de erro.

        O cartafol de output_path é temporal e só deste diagrama: pódense deixar
        nel ficheiros auxiliares. Chámase desde varios fíos á vez.
        """
        raise NotImplementedError


def run_tool(command: list[str], context: RenderContext, *, input: str | None = None,
             env: dict[str, str] | None = None, cwd: Path | None = None) -> str:
    """Executa un programa, no cartafol do documento. Devolve '' ou o erro."""
    try:
        result = run_process(command, input=input, env=env, timeout=context.timeout,
                             cwd=cwd or context.source_dir, temp_dir=context.temp_dir)
    except subprocess.TimeoutExpired:
        return f'non rematou en {context.timeout} s'
    except OSError as error:
        return f'erro ao executar: {error}'
    if result.returncode:
        detail = (result.stderr or result.stdout or '').strip()
        return f'devolveu {result.returncode}: {detail[:300]}'
    return ''
