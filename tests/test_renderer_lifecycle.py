"""Tests for the lifecycle every single and group renderer shares."""

from __future__ import annotations

import pytest

from progress_bar import (
    GroupRendererFactory,
    ProgressBarBackend,
    ProgressGroupRenderer,
    ProgressRenderer,
    ProgressSettings,
    RenderEnvironment,
    RendererFactory,
    backends,
)
from tests.terminal_stream_stub import TerminalStreamStub


class TestProgressRenderer:
    """Rules of :class:`ProgressRenderer`, seen through the silent backend."""

    def _build(self) -> ProgressRenderer:
        return RendererFactory(RenderEnvironment(TerminalStreamStub())).create(
            ProgressBarBackend.SILENT, ProgressSettings(total=3)
        )

    def test_starting_twice_is_rejected(self) -> None:
        with self._build() as renderer, pytest.raises(RuntimeError, match="already"):
            renderer.start()

    def test_steps_need_a_started_bar(self) -> None:
        renderer = self._build()
        with pytest.raises(RuntimeError, match="not started"):
            renderer.advance()
        renderer.start()
        renderer.finish()
        with pytest.raises(RuntimeError, match="not started"):
            renderer.advance()
        assert renderer.completed == 0

    def test_finishing_an_idle_bar_writes_nothing(self) -> None:
        stream = TerminalStreamStub()
        renderer = RendererFactory(RenderEnvironment(stream)).create(
            ProgressBarBackend.PLAIN, ProgressSettings(total=3)
        )
        renderer.finish()
        assert stream.getvalue() == ""


class TestProgressGroupRenderer:
    """Rules of :class:`ProgressGroupRenderer`, seen through the silent backend."""

    def _build(self) -> ProgressGroupRenderer:
        return GroupRendererFactory(RenderEnvironment(TerminalStreamStub())).create(
            ProgressBarBackend.SILENT
        )

    def test_starting_twice_is_rejected(self) -> None:
        with self._build() as renderer, pytest.raises(RuntimeError, match="already"):
            renderer.start()

    def test_bars_need_a_started_group(self) -> None:
        renderer = self._build()
        with pytest.raises(RuntimeError, match="not started"):
            renderer.add_bar("a", ProgressSettings())
        with pytest.raises(RuntimeError, match="not started"):
            renderer.advance_bar("a")
        assert renderer.open_keys == ()

    def test_unknown_and_negative_steps_are_rejected(self) -> None:
        with self._build() as renderer:
            renderer.add_bar("a", ProgressSettings())
            with pytest.raises(KeyError):
                renderer.advance_bar("b")
            with pytest.raises(ValueError, match="-1"):
                renderer.advance_bar("a", -1)
            with pytest.raises(KeyError):
                renderer.completed_of("b")
            assert renderer.completed_of("a") == 0

    def test_key_of_a_finished_bar_is_free_again(self) -> None:
        with self._build() as renderer:
            renderer.add_bar("a", ProgressSettings())
            renderer.advance_bar("a", 3)
            renderer.finish_bar("a")
            renderer.finish_bar("a")
            assert not renderer.is_open("a")
            renderer.add_bar("a", ProgressSettings())
            assert renderer.completed_of("a") == 0


class TestBackendsPackage:
    """Renderer classes imported on first access."""

    @pytest.mark.parametrize("name", backends.__all__)
    def test_every_exported_name_is_its_class(self, name: str) -> None:
        pytest.importorskip("tqdm")
        pytest.importorskip("rich")
        pytest.importorskip("progressbar")
        pytest.importorskip("alive_progress")
        assert getattr(backends, name).__name__ == name

    def test_unknown_name_is_rejected(self) -> None:
        with pytest.raises(AttributeError, match="NoRenderer"):
            getattr(backends, "NoRenderer")  # noqa: B009

    @pytest.mark.parametrize("backend", ProgressBarBackend)
    def test_factories_create_the_requested_backend(
        self, backend: ProgressBarBackend
    ) -> None:
        if backend.is_third_party:
            pytest.importorskip(backend.module_name)
        environment = RenderEnvironment(TerminalStreamStub())
        renderer = RendererFactory(environment).create(backend, ProgressSettings())
        assert renderer.backend is backend
        assert renderer.environment is environment
        if backend.is_group_supported:
            group_renderer = GroupRendererFactory(environment).create(backend)
            assert group_renderer.backend is backend
            assert group_renderer.environment is environment
