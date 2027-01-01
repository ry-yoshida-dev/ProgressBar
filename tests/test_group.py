"""Tests for the group of concurrent progress bars."""

from __future__ import annotations

import threading
from contextlib import closing

import pytest

from progress_bar import (
    GroupRendererFactory,
    ProgressBarBackend,
    ProgressBarGroup,
    ProgressBarSnapshot,
    ProgressSettings,
    RenderEnvironment,
)
from tests.terminal_stream_stub import TerminalStreamStub


class TestProgressBarGroup:
    """Behaviour of :class:`ProgressBarGroup` and the bars it hands out."""

    def _build(
        self,
        backend: ProgressBarBackend = ProgressBarBackend.SILENT,
        stream: TerminalStreamStub | None = None,
    ) -> ProgressBarGroup:
        return ProgressBarGroup(
            backend=backend,
            environment=RenderEnvironment(
                TerminalStreamStub() if stream is None else stream
            ),
        )

    def test_bars_count_their_own_steps(self) -> None:
        with self._build() as group:
            first = group.add(total=3)
            second = group.add(total=5)
            first.advance(2)
            second.advance(4)
            assert first.completed == 2
            assert second.completed == 4
            first.finish()
            second.finish()
        assert not group.is_active

    def test_adding_a_bar_requires_a_started_group(self) -> None:
        group = self._build()
        with pytest.raises(RuntimeError):
            group.add(total=1)

    def test_starting_twice_is_rejected(self) -> None:
        with self._build() as group, pytest.raises(RuntimeError):
            group.start()

    def test_finished_bar_rejects_new_steps(self) -> None:
        with self._build() as group:
            bar = group.add(total=2)
            bar.finish()
            with pytest.raises(RuntimeError):
                bar.advance()

    def test_negative_step_is_rejected(self) -> None:
        with self._build() as group:
            bar = group.add(total=2)
            with pytest.raises(ValueError):
                bar.advance(-1)

    def test_zero_step_leaves_the_bar_untouched(self) -> None:
        with self._build() as group:
            bar = group.add(total=2)
            bar.advance(0)
            assert bar.completed == 0
            assert bar.is_active

    def test_finishing_a_bar_twice_is_ignored(self) -> None:
        with self._build() as group:
            bar = group.add(total=1)
            bar.finish()
            bar.finish()
            assert not bar.is_active

    def test_bar_used_as_a_context_manager_is_finished(self) -> None:
        with self._build() as group:
            with group.add(total=2) as bar:
                bar.advance(2)
            assert not bar.is_active

    def test_report_infers_the_total_and_finishes_the_bar(self) -> None:
        stream = TerminalStreamStub(is_terminal=False)
        with self._build(ProgressBarBackend.PLAIN, stream) as group:
            items = list(group.report([1, 2, 3], description="items"))
        assert items == [1, 2, 3]
        assert "items: [" in stream.getvalue()
        assert "(3/3)" in stream.getvalue()

    def test_report_of_a_bar_finishes_it_when_closed_early(self) -> None:
        with self._build() as group:
            bar = group.add(total=10)
            with closing(bar.report(range(10))) as items:
                for item in items:
                    if item == 2:
                        break
            assert bar.completed == 2
            assert not bar.is_active

    def test_bars_can_be_advanced_from_several_threads(self) -> None:
        step_count = 500
        with self._build() as group:
            bars = [group.add(total=step_count) for _ in range(4)]

            def advance_all(index: int) -> None:
                for _ in range(step_count):
                    bars[index].advance()

            threads = [
                threading.Thread(target=advance_all, args=(index,))
                for index in range(len(bars))
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            assert [bar.completed for bar in bars] == [step_count] * len(bars)

    def test_finishing_the_group_finishes_every_open_bar(self) -> None:
        stream = TerminalStreamStub(is_terminal=False)
        with self._build(ProgressBarBackend.PLAIN, stream) as group:
            bar = group.add(total=4, description="left open")
            bar.advance(3)
        assert "left open: [" in stream.getvalue()
        assert "(3/4)" in stream.getvalue()

    def test_steps_of_a_bar_outliving_the_group_are_ignored(self) -> None:
        with self._build() as group:
            bar = group.add(total=4)
        bar.advance()
        assert bar.completed == 1

    def test_disabled_group_is_silent(self) -> None:
        stream = TerminalStreamStub()
        group = ProgressBarGroup(
            backend=ProgressBarBackend.PLAIN,
            is_enabled=False,
            environment=RenderEnvironment(stream),
        )
        with group:
            group.add(total=2, description="hidden").advance(2)
        assert group.backend is ProgressBarBackend.SILENT
        assert stream.getvalue() == ""

    def test_backend_without_group_support_is_replaced(self) -> None:
        with pytest.warns(UserWarning):
            group = self._build(ProgressBarBackend.ALIVE_PROGRESS)
        assert group.backend.is_group_supported

    def test_factory_rejects_a_backend_without_group_support(self) -> None:
        factory = GroupRendererFactory(RenderEnvironment(TerminalStreamStub()))
        with pytest.raises(ValueError):
            factory.create(ProgressBarBackend.ALIVE_PROGRESS)

    def test_report_displays_its_bar_before_iteration_starts(self) -> None:
        stream = TerminalStreamStub()
        with self._build(ProgressBarBackend.PLAIN, stream) as group:
            items = group.report([1, 2], description="first")
            group.add(total=1, description="second").finish()
            rendered = stream.getvalue()
            assert list(items) == [1, 2]
        assert 0 <= rendered.index("first: [") < rendered.index("second: [")

    def test_snapshot_reads_the_open_bars_in_the_order_added(self) -> None:
        with self._build() as group:
            first = group.add(total=4, description="first", unit="file")
            second = group.add(description="second")
            first.advance(1)
            second.advance(3)
            snapshots = group.snapshot()
            assert [bar.settings.description for bar in snapshots] == [
                "first",
                "second",
            ]
            assert [bar.completed for bar in snapshots] == [1, 3]
            assert snapshots[0].settings.unit == "file"
            assert snapshots[0].fraction == 0.25
            assert snapshots[1].fraction is None
            assert all(bar.elapsed_seconds >= 0 for bar in snapshots)
            first.finish()
            assert [bar.settings.description for bar in group.snapshot()] == ["second"]

    def test_snapshot_of_an_idle_group_is_empty(self) -> None:
        group = self._build()
        assert group.snapshot() == ()
        with group:
            group.add(total=1)
        assert group.snapshot() == ()

    def test_disabled_group_is_read_through_snapshots(self) -> None:
        with ProgressBarGroup(is_enabled=False) as group:
            group.add(total=2, description="steps").advance()
            (bar,) = group.snapshot()
            assert bar.completed == 1

    def test_report_keeps_a_total_given_by_the_caller(self) -> None:
        with self._build() as group:
            items = group.report([1, 2], total=5)
            assert group.snapshot()[0].settings.total == 5
            assert list(items) == [1, 2]

    def test_events_of_unknown_bars_are_ignored(self) -> None:
        settings = ProgressSettings(total=3)
        group = self._build()
        group.open_bar("early", settings)
        with group:
            group.open_bar("a", settings)
            group.advance_bar("a", 2)
            group.open_bar("a", settings)
            group.advance_bar("b", 1)
            group.finish_bar("b")
            assert [bar.completed for bar in group.snapshot()] == [2]
        group.finish_bar("a")
        group.finish()

    def test_disabled_group_lists_the_installed_backends(self) -> None:
        assert ProgressBarBackend.PLAIN in self._build().installed_backends


class TestProgressBarSnapshot:
    """Fractions and estimates of :class:`ProgressBarSnapshot`."""

    def test_estimate_follows_the_pace_so_far(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=4), 1, 10.0)
        assert bar.estimate_remaining_seconds() == pytest.approx(30.0)

    def test_estimate_waits_for_the_minimums(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=100), 2, 10.0)
        assert bar.estimate_remaining_seconds(minimum_fraction=0.05) is None
        assert bar.estimate_remaining_seconds(minimum_elapsed_seconds=20.0) is None

    def test_no_estimate_without_a_total_or_a_step(self) -> None:
        assert ProgressBarSnapshot(ProgressSettings(), 5, 1.0).fraction is None
        assert (
            ProgressBarSnapshot(ProgressSettings(), 5, 1.0).estimate_remaining_seconds()
            is None
        )
        assert (
            ProgressBarSnapshot(
                ProgressSettings(total=3), 0, 1.0
            ).estimate_remaining_seconds()
            is None
        )

    def test_empty_task_is_complete(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=0), 0, 0.0)
        assert bar.fraction == 1.0

    def test_negative_counts_are_rejected(self) -> None:
        with pytest.raises(ValueError):
            ProgressBarSnapshot(ProgressSettings(total=1), -1, 0.0)
        with pytest.raises(ValueError):
            ProgressBarSnapshot(ProgressSettings(total=1), 0, -1.0)
        with pytest.raises(ValueError):
            ProgressBarSnapshot(
                ProgressSettings(total=1), 0, 0.0
            ).estimate_remaining_seconds(minimum_fraction=2.0)

    def test_more_steps_than_the_total_are_complete(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=2), 3, 10.0)
        assert bar.fraction == 1.0
        assert bar.estimate_remaining_seconds() == 0.0

    def test_minimums_are_inclusive(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=4), 1, 10.0)
        assert bar.estimate_remaining_seconds(0.25, 10.0) == pytest.approx(30.0)

    def test_negative_minimum_time_is_rejected(self) -> None:
        bar = ProgressBarSnapshot(ProgressSettings(total=1), 0, 0.0)
        with pytest.raises(ValueError, match="minimum_elapsed_seconds"):
            bar.estimate_remaining_seconds(minimum_elapsed_seconds=-1.0)
