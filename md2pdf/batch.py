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
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from .converter import ConversionOptions, convert_one
from .metadata import _find_metadata_file
from .process import exit_on_signals

# Documento, saída, template e opcións
Job = tuple[Path, Path, Path | None, ConversionOptions]

# Prazo para que os procesos pechen os seus programas e borren os temporais
_STOP_SECONDS = 5.0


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
    try:
        with contextlib.redirect_stdout(_Capture(log, 'stdout')), \
             contextlib.redirect_stderr(_Capture(log, 'stderr')):
            return convert_one(*job), log
    except SystemExit as leaving:
        # Chegou un sinal e xa se limpou todo. O executor atraparía a excepción
        # e este proceso seguiría vivo, á espera de máis traballo.
        os._exit(leaving.code)


def _stop_workers() -> None:
    """Remata os procesos en marcha, con tempo para que pechen os seus programas."""
    children = multiprocessing.active_children()
    for child in children:
        child.terminate()
    deadline = time.monotonic() + _STOP_SECONDS
    for child in children:
        child.join(max(0.0, deadline - time.monotonic()))
        child.kill()


def convert_jobs(jobs: list[Job], workers: int) -> list[bool]:
    """Converte todos os documentos e di de cada un se saíu ben.

    Con varios á vez, as mensaxes de cada un saen xuntas e na orde de entrada.
    """
    if workers <= 1 or len(jobs) <= 1:
        return [convert_one(*job) for job in jobs]
    results: list[bool] = []
    with ProcessPoolExecutor(min(workers, len(jobs)), initializer=_init_worker) as pool:
        try:
            for success, log in pool.map(_convert_captured, jobs):
                for stream, text in log:
                    getattr(sys, stream).write(text)
                sys.stdout.flush()
                results.append(success)
        except BrokenProcessPool:
            print('  ✗ ERRO: un dos procesos rematou de golpe, quizais por falta de '
                  'memoria. Proba con menos documentos á vez (-j)', file=sys.stderr)
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            _stop_workers()
            raise
    return results + [False] * (len(jobs) - len(results))


def convert_all(jobs: list[Job], workers: int) -> int:
    """Converte todos os documentos, imprime o resumo e devolve cantos fallaron."""
    failed = convert_jobs(jobs, workers).count(False)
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
