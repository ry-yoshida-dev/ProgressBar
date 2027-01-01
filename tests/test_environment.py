"""Tests for the detection of the runtime environment."""

from __future__ import annotations

import sys
from io import StringIO
from types import ModuleType

import pytest

from progress_bar import RenderEnvironment
from tests.terminal_stream_stub import TerminalStreamStub
from tests.zmq_interactive_shell import ZMQInteractiveShell


class TestRenderEnvironment:
    """Behaviour of :class:`RenderEnvironment`."""

    def _install_ipython(self, monkeypatch: pytest.MonkeyPatch, shell: object) -> None:
        module = ModuleType("IPython")
        module.__dict__["get_ipython"] = lambda: shell
        monkeypatch.setitem(sys.modules, "IPython", module)

    def test_standard_error_is_the_default_stream(self) -> None:
        assert RenderEnvironment().stream is sys.stderr

    def test_closed_stream_is_no_terminal(self) -> None:
        stream = StringIO()
        stream.close()
        assert not RenderEnvironment(stream).is_terminal

    @pytest.mark.parametrize(
        ("is_terminal", "term", "is_supported"),
        [
            (True, "xterm", True),
            (True, "dumb", False),
            (False, "xterm", False),
            (False, "dumb", False),
        ],
    )
    def test_redrawing_needs_a_capable_terminal(
        self,
        monkeypatch: pytest.MonkeyPatch,
        is_terminal: bool,
        term: str,
        is_supported: bool,
    ) -> None:
        monkeypatch.setenv("TERM", term)
        environment = RenderEnvironment(TerminalStreamStub(is_terminal))
        assert environment.is_rich_rendering_supported is is_supported

    def test_notebook_redraws_without_a_terminal(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._install_ipython(monkeypatch, ZMQInteractiveShell())
        environment = RenderEnvironment(TerminalStreamStub(is_terminal=False))
        assert environment.is_notebook
        assert environment.is_rich_rendering_supported

    @pytest.mark.parametrize("shell", [None, object()])
    def test_other_uses_of_ipython_are_no_notebook(
        self, monkeypatch: pytest.MonkeyPatch, shell: object
    ) -> None:
        self._install_ipython(monkeypatch, shell)
        assert not RenderEnvironment(TerminalStreamStub()).is_notebook
        monkeypatch.setitem(sys.modules, "IPython", ModuleType("IPython"))
        assert not RenderEnvironment(TerminalStreamStub()).is_notebook
