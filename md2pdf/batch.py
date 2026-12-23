"""
batch.py — Conversión de varios documentos, á vez se se pide, e vixilancia.

Vai á parte de __main__.py porque os procesos de -j importan de aquí as súas
funcións, e as do módulo que se executa con python -m non se poden importar.
"""

import contextlib
import io
import multiprocessing
import os
import signal
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .converter import ConversionOptions, convert_one
from .metadata import _find_metadata_file
from .process import exit_on_signals

# Documento, saída, template e opcións
Job = tuple[Path, Path, Path | None, ConversionOptions]


class _Capture(io.TextIOBase):
    """Garda o que se imprime nun fluxo, na orde en que saíu."""

    def __init__(self, log: list[tuple[str, str]], stream: str) -> None:
        self._log, self._stream = log, stream

    def write(self, text: str) -> int:
        self._log.append((self._stream, text))
        return len(text)


def _init_worker() -> None:
    # Ctrl+C chega a todos os procesos: atende só o principal, que pecha estes
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    exit_on_signals()


def _convert_captured(job: Job) -> tuple[bool, list[tuple[str, str]]]:
    log: list[tuple[str, str]] = []
    with contextlib.redirect_stdout(_Capture(log, 'stdout')), \
         contextlib.redirect_stderr(_Capture(log, 'stderr')):
        return convert_one(*job), log


def convert_all(jobs: list[Job], workers: int) -> int:
    """Converte todos os documentos e devolve cantos fallaron.

    Con varios á vez, as mensaxes de cada un saen xuntas e na orde de entrada.
    """
    if workers <= 1 or len(jobs) <= 1:
        failed = sum(not convert_one(*job) for job in jobs)
    else:
        failed = 0
        # Python lanza estes procesos con -c, que busca os módulos primeiro no
        # cartafol actual: un random.py que houbese nel executábase.
        os.environ.setdefault('PYTHONSAFEPATH', '1')
        with ProcessPoolExecutor(min(workers, len(jobs)),
                                 initializer=_init_worker) as pool:
            try:
                for success, log in pool.map(_convert_captured, jobs):
                    for stream, text in log:
                        getattr(sys, stream).write(text)
                    sys.stdout.flush()
                    failed += not success
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                for child in multiprocessing.active_children():
                    child.terminate()
                raise
    if len(jobs) > 1:
        print(f'\n  ✓ {len(jobs) - failed} convertidos'
              + (f', ✗ {failed} con erros' if failed else ''))
    print()
    return failed


# ── Vixilancia ────────────────────────────────────────────────

def modification_times(jobs: list[Job]) -> dict[Path, dict[Path, int]]:
    """Datas de cada Markdown e do ficheiro de metadatos que usa."""
    result = {}
    for source, *_ in jobs:
        times = result[source] = {}
        for path in (source, _find_metadata_file(source)):
            with contextlib.suppress(OSError):
                if path:
                    times[path] = path.stat().st_mtime_ns
    return result


def watch(jobs: list[Job], workers: int, seen: dict[Path, dict[Path, int]]) -> None:
    """Recompila cada documento cando cambia el ou os seus metadatos."""
    names = dict.fromkeys(path.name for times in seen.values() for path in times)
    print(f'  👁  Vixiando: {", ".join(names)}')
    print('  Ctrl+C para saír.\n')
    while True:
        time.sleep(1)
        # As datas tómanse antes de converter: o que se garde mentres tanto
        # detéctase na volta seguinte.
        current = modification_times(jobs)
        # Un ficheiro que falta estase gardando: agárdase por el
        changed = [job for job in jobs
                   if job[0] in current[job[0]] and current[job[0]] != seen[job[0]]]
        if changed:
            print(f'  ↻  Cambio detectado en: {", ".join(job[0].name for job in changed)}\n')
            seen = {**seen, **{job[0]: current[job[0]] for job in changed}}
            convert_all(changed, workers)
