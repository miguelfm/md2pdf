"""
process.py — Execución dos programas externos.

Pandoc lanza LuaLaTeX, e mmdc lanza Chromium. Matar só o proceso directo deixaba
os outros traballando de fondo, así que cada programa vai no seu propio grupo de
procesos, que se pecha enteiro se vence o prazo ou se se interrompe md2pdf.
"""

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TypeVar

POSIX = os.name == 'posix'
_GRACE_SECONDS = 2.0

_running: set[subprocess.Popen] = set()
_closing = threading.Event()        # interrompeuse parallel(): non lanzar máis

T = TypeVar('T')
R = TypeVar('R')


def run(command: list[str], *, input: str | None = None,
        timeout: float | None = None, cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
        temp_dir: Path | None = None) -> subprocess.CompletedProcess:
    """Executa un programa coa saída capturada en UTF-8.

    Sen `input`, a entrada vai pechada. `env` engádese ao contorno actual, e en
    `temp_dir` quedan os ficheiros temporais do programa: Chromium non borra os
    seus, e LuaLaTeX tampouco se hai que matalo.

    Lanza OSError se non se pode executar e subprocess.TimeoutExpired se vence o
    prazo; nese caso, e en calquera interrupción, non queda ningún proceso.
    """
    variables = {**os.environ, **(env or {})}
    if temp_dir:
        variables.update(dict.fromkeys(('TMPDIR', 'TMP', 'TEMP'), str(temp_dir)))
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        # As mensaxes dos programas de Windows poden vir en cp1252
        encoding='utf-8', errors='replace',
        cwd=cwd, env=variables, start_new_session=POSIX,
    ) as process:
        _running.add(process)
        try:
            if _closing.is_set():
                raise InterruptedError('interrompido')
            stdout, stderr = process.communicate(input, timeout=timeout)
        except BaseException:
            _kill_tree(process)
            raise
        finally:
            _running.discard(process)
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def parallel(function: Callable[[T], R], items: Iterable[T], workers: int) -> list[R]:
    """Coma map(), pero en varios fíos, para funcións que lanzan programas.

    Ctrl+C ou un kill só chegan ao fío principal: os programas dos demais hai
    que pechalos desde aquí, e non lanzar os que quedaban por facer.
    """
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            try:
                return list(pool.map(function, items))
            except BaseException:
                _closing.set()
                pool.shutdown(wait=False, cancel_futures=True)
                for process in list(_running):
                    _kill_tree(process)
                raise
    finally:
        _closing.clear()


def _kill_tree(process: subprocess.Popen) -> None:
    """Pecha o programa e todos os que lanzou."""
    if not POSIX:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)],
                       capture_output=True, check=False)
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
            deadline = time.monotonic() + _GRACE_SECONDS
            while time.monotonic() < deadline:
                process.poll()                  # recolle o proceso directo
                os.killpg(process.pid, 0)       # falla cando non queda ningún
                time.sleep(0.02)
        except (ProcessLookupError, PermissionError):
            return


def exit_on_signals() -> None:
    """Un kill ou o peche do terminal rematan como Ctrl+C: coa limpeza feita.

    Sen isto, Python morre sen executar os bloques finally, e quedarían Pandoc
    e LuaLaTeX en marcha e os ficheiros temporais sen borrar.
    """
    def leave(signum, _frame):
        # Un segundo sinal non debe cortar a limpeza a medias
        signal.signal(signum, signal.SIG_IGN)
        sys.exit(128 + signum)

    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), leave)
