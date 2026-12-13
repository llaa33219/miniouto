"""Test-suite isolation.

Three jobs, all of which must happen *before* any test runs:

1. Point ``$MINIOUTO_HOME`` at a throwaway directory. ``storage.paths`` binds
   ``ROOT`` from that variable at import time, so a test that writes a session
   or a subagent result would otherwise land in the user's real ``~/.miniouto``.
   The assignment is module-level and comes first -- ``conftest.py`` is imported
   before any test module, so nothing under ``miniouto`` can have resolved
   ``ROOT`` yet.
2. Reset the module-level caches between tests, so one test's modelslist/model lookups
   or coreouto provider registrations never leak into the next. The repetition
   watchdog's counters and stream buffers are module state too, so they reset
   here as well.
3. Refuse to start a detached child. The wake/bg spawns (`core/wake.py:ensure_wake`,
   `cli/chat.py:_detach`) go through the ``subprocess.Popen`` module attribute, so
   a test that reaches one by accident would otherwise launch a REAL
   ``miniouto chat --alarms -c`` run: it can call a provider and write into the
   next test's storage. See ``_install_popen_guard``.

``miniouto`` symbols are imported inside the fixture body on purpose: a
top-level import here would bind ``paths.ROOT`` at import time, which is
already true, and hides the ordering requirement. The lazy import keeps it
explicit and makes the env var above provably in place first.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest

# Must stay the first executable statement in this module.
TEST_HOME: Path = Path(tempfile.mkdtemp(prefix="miniouto-test-home-"))
os.environ["MINIOUTO_HOME"] = str(TEST_HOME)


def _clear_model_cache(context: Any) -> None:
    """Drop ``context._MODEL_CACHE``, however the module exposes clearing it.

    ``clear_model_cache()`` is the intended API; the dict fallback keeps this
    working on revisions that still expose only the raw dict.
    """

    clear = getattr(context, "clear_model_cache", None)
    if callable(clear):
        clear()
        return
    cache: dict[Any, Any] = getattr(context, "_MODEL_CACHE", {})
    cache.clear()


def _is_detached_miniouto_spawn(
    args: tuple[Any, ...], kwargs: dict[str, Any]
) -> bool:
    """Return True only for detached ``python -m miniouto ...`` Popen calls."""

    if not kwargs.get("start_new_session"):
        return False
    argv = args[0] if args else kwargs.get("args")
    if not isinstance(argv, (list, tuple)):
        return False
    return any(
        argv[i] == "-m" and argv[i + 1] == "miniouto"
        for i in range(len(argv) - 1)
    )


def _install_popen_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse to start a detached child: no real wake/bg run may leave the suite.

    The two detached spawns -- `core/wake.py:ensure_wake` and
    `cli/chat.py:_detach` -- look ``subprocess.Popen`` up as a MODULE ATTRIBUTE,
    so this guard replaces that attribute. Without it a test that reaches a
    spawn by accident (an alarm delivered to an unowned session that has a
    queued message, which is exactly ``ensure_wake``'s trigger) launches a REAL
    ``miniouto chat --alarms -c`` run. That child outlives the test and can call
    a provider, and it writes session files / markers into whatever storage the
    NEXT test is using.

    Only the DETACHED miniouto shape is intercepted: ``start_new_session=True``
    AND a list/tuple ``argv`` containing consecutive ``"-m", "miniouto"`` tokens
    (the shape shared by ``wake_argv`` and ``_bg_argv``). ``start_new_session=True``
    alone is NOT enough because ``asyncio``'s subprocess transport goes through
    the same ``subprocess.Popen`` global on Unix, and the TUI chat child
    (``cli/tui/app.py:_run_chat_child``) also spawns with
    ``start_new_session=True`` (for process-group kill). String (shell) ``args``
    are never intercepted. Every other ``Popen`` reaches the real class, on
    purpose:

    * ``cli/tui/app.py:_run_chat_child`` starts legitimate TUI chat children via
      ``asyncio.create_subprocess_exec(..., start_new_session=True)``; in tests
      that spawn a real helper subprocess (e.g. ``python -c ...``), it stays real.
    * ``cli/tui/bridge.py`` starts its CLI children through ``subprocess.run``,
      which looks the SAME ``Popen`` global up internally. Blocking it would
      break the TUI's ``config show`` / ``config set`` lane, so it stays real.
    * ``tests/test_spawn_state.py`` needs a genuinely finished child to prove a
      dead pid reads as dead; it never passes ``start_new_session``.

    The double starts no process and reports THIS runner's pid: a live pid, so a
    marker stamped with it still reads as "a live wake run" (the liveness tests).
    A test that wants to inspect the argv installs its own double on top --
    ``conftest`` fixtures run first, so a module's autouse fixture overwrites this
    one, never the reverse (see ``tests/test_auto_wake.py``).
    """

    real_popen = subprocess.Popen

    class _Detached:
        """The stand-in child: a pid and nothing else."""

        pid = os.getpid()

    class Guard:
        def __new__(cls, *args: Any, **kwargs: Any) -> Any:
            if _is_detached_miniouto_spawn(args, kwargs):
                return _Detached()
            return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Guard)


@pytest.fixture(autouse=True)
def _isolate_module_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset every module-level cache, and refuse every detached spawn."""

    from miniouto.cli.tui import ChatTUI
    from miniouto.cli.tui import bridge as tui_bridge
    from miniouto.core import context, modelslist, providers, repetition

    # Before the test, not after: a wake child spawned during the FIRST test
    # would otherwise be real. `monkeypatch` restores the real `Popen` on
    # teardown, so the guard never outlives the test that needed it.
    _install_popen_guard(monkeypatch)

    # The TUI's CLI-read memo is module state too: one test's `config show`
    # answer must not serve the next test's storage.
    tui_bridge._SHOW_CACHE.clear()
    yield
    # A cancelled worker's THREAD keeps its `subprocess.run` alive to
    # completion; what that child writes must not land in the NEXT test's
    # storage. Wait every bridge child out before the isolation ends.
    tui_bridge.wait_for_children()

    # Booting ChatTUI starts a real update worker. Update tests opt back into
    # the real coroutine with a fake response; other tests never touch PyPI.
    async def skip_update_check(self: ChatTUI) -> None:
        return None

    monkeypatch.setattr(ChatTUI, "_check_for_updates", skip_update_check)

    _clear_model_cache(context)
    modelslist.clear_cache()
    providers.clear_coreouto_state()
    # The watchdog's counters AND its per-actor stream buffers: a test that
    # fed deltas must not leave a half-counted phrase behind for the next.
    repetition.reset()
