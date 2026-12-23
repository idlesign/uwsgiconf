import ctypes
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import freezegun
import pytest
import pyuwsgi
from django.utils import timezone as django_timezone

from uwsgiconf import uwsgi
from uwsgiconf.config import Section
from uwsgiconf.runtime.scheduling import register_cron
from uwsgiconf.runtime.signals import Signal


class Calendar(ctypes.Structure):
    # POSIX struct tm fields preceding the platform-specific extensions.
    _fields_ = [(name, ctypes.c_int) for name in (
        "second", "minute", "hour", "day", "month", "year", "weekday", "yearday", "isdst",
    )]


class Hook(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("run", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)),
        ("next", ctypes.c_void_p),
    ]


@pytest.fixture(scope="module")
def native():
    lib = ctypes.CDLL(pyuwsgi.__file__)
    lib.uwsgi_register_base_hooks.argtypes = []
    lib.uwsgi_register_base_hooks.restype = None
    lib.uwsgi_register_base_hooks()
    lib.uwsgi_hook_by_name.argtypes = [ctypes.c_char_p]
    lib.uwsgi_hook_by_name.restype = ctypes.POINTER(Hook)
    lib.localtime.argtypes = [ctypes.POINTER(ctypes.c_long)]
    lib.localtime.restype = ctypes.POINTER(Calendar)
    lib.uwsgi_cron_task_needs_execution.argtypes = [ctypes.POINTER(Calendar)] + [ctypes.c_int] * 5
    lib.uwsgi_cron_task_needs_execution.restype = ctypes.c_int

    return lib


@pytest.fixture
def run_hooks(native, monkeypatch):
    previous_tz = os.environ.get("TZ")
    buffers = []

    def run(section, phase):
        for line in section.as_configuration().format(stamp=False).splitlines():
            key, _, value = line.partition(" = ")

            if key == "env":
                name, _, value = value.partition("=")
                monkeypatch.setenv(name, value)

            if key != f"hook-{phase}":
                continue

            action, _, args = value.partition(":")
            hook = native.uwsgi_hook_by_name(action.encode())
            assert hook
            buffer = ctypes.create_string_buffer(args.encode())
            # putenv keeps the supplied pointer until TZ is restored.
            buffers.append(buffer)
            assert hook.contents.run(buffer) == 0

    try:
        yield run

    finally:

        if previous_tz is None:
            os.unsetenv("TZ")

        else:
            os.putenv("TZ", previous_tz)

        time.tzset()


@pytest.mark.parametrize("phase", ["post-fork", "as-mule"])
@pytest.mark.parametrize(("tz", "expected_index"), [("Europe/Moscow", 0), ("UTC", 1)])
@pytest.mark.parametrize(
    ("rules", "start_utc", "minutes", "width", "runs_utc"),
    [
        pytest.param(
            {"hour": 13, "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            (["2025-02-05T10:00+00:00"], ["2025-02-05T13:00+00:00"]), id="exact-hour",
        ),
        pytest.param(
            {"hour": -13, "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            (["2025-02-05T10:00+00:00", "2025-02-05T21:00+00:00"],
             ["2025-02-05T00:00+00:00", "2025-02-05T13:00+00:00"]), id="negative-thirteen-hours",
        ),
        pytest.param(
            {"hour": -4, "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            ([
                "2025-02-05T01:00+00:00", "2025-02-05T05:00+00:00", "2025-02-05T09:00+00:00",
                "2025-02-05T13:00+00:00", "2025-02-05T17:00+00:00", "2025-02-05T21:00+00:00",
            ], [
                "2025-02-05T00:00+00:00", "2025-02-05T04:00+00:00", "2025-02-05T08:00+00:00",
                "2025-02-05T12:00+00:00", "2025-02-05T16:00+00:00", "2025-02-05T20:00+00:00",
            ]), id="negative-hour",
        ),
        pytest.param(
            {"hour": -13}, "2025-02-05T00:00+00:00", 1440, 60,
            (["2025-02-05T10:00+00:00", "2025-02-05T21:00+00:00"],
             ["2025-02-05T00:00+00:00", "2025-02-05T13:00+00:00"]), id="every-minute-in-matching-hour",
        ),
        pytest.param(
            {"hour": 13, "minute": -17}, "2025-02-05T00:00+00:00", 1440, 1,
            ([
                "2025-02-05T10:00+00:00", "2025-02-05T10:17+00:00",
                "2025-02-05T10:34+00:00", "2025-02-05T10:51+00:00",
            ], [
                "2025-02-05T13:00+00:00", "2025-02-05T13:17+00:00",
                "2025-02-05T13:34+00:00", "2025-02-05T13:51+00:00",
            ]), id="negative-minute",
        ),
        pytest.param(
            {}, "2025-02-04T21:00+00:00", 4, 4,
            (["2025-02-04T21:00+00:00"], ["2025-02-04T21:00+00:00"]), id="wildcards",
        ),
        pytest.param(
            {"hour": "10-18/2", "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            ([
                "2025-02-05T07:00+00:00", "2025-02-05T09:00+00:00", "2025-02-05T11:00+00:00",
                "2025-02-05T13:00+00:00", "2025-02-05T15:00+00:00",
            ], [
                "2025-02-05T10:00+00:00", "2025-02-05T12:00+00:00", "2025-02-05T14:00+00:00",
                "2025-02-05T16:00+00:00", "2025-02-05T18:00+00:00",
            ]), id="hour-range",
        ),
        pytest.param(
            {"hour": 0, "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            (["2025-02-05T21:00+00:00"], ["2025-02-05T00:00+00:00"]), id="midnight",
        ),
        pytest.param(
            {"hour": -25, "minute": 0}, "2025-02-05T00:00+00:00", 1440, 1,
            (["2025-02-05T21:00+00:00"], ["2025-02-05T00:00+00:00"]), id="step-exceeding-hours",
        ),
        pytest.param(
            {"hour": 13, "minute": "10-20/5"}, "2025-02-05T00:00+00:00", 1440, 1,
            (["2025-02-05T10:10+00:00", "2025-02-05T10:15+00:00", "2025-02-05T10:20+00:00"],
             ["2025-02-05T13:10+00:00", "2025-02-05T13:15+00:00", "2025-02-05T13:20+00:00"]), id="minute-range",
        ),
        pytest.param(
            {"day": 10, "weekday": 7, "hour": 0, "minute": 0}, "2025-02-08T21:00+00:00", 2880, 1,
            (["2025-02-08T21:00+00:00", "2025-02-09T21:00+00:00"],
             ["2025-02-09T00:00+00:00", "2025-02-10T00:00+00:00"]), id="day-or-weekday",
        ),
        pytest.param(
            {"day": -2, "weekday": 7, "hour": 0, "minute": 0}, "2025-02-15T21:00+00:00", 1440, 1,
            (["2025-02-15T21:00+00:00"], ["2025-02-16T00:00+00:00"]), id="negative-day-and-weekday",
        ),
        pytest.param(
            {"weekday": "0-0", "hour": 0, "minute": 0}, "2025-02-08T21:00+00:00", 1440, 1,
            (["2025-02-08T21:00+00:00"], ["2025-02-09T00:00+00:00"]), id="weekday-range",
        ),
        pytest.param(
            {"month": 1, "day": 1, "hour": 0, "minute": 0}, "2024-12-31T20:00+00:00", 360, 1,
            (["2024-12-31T21:00+00:00"], ["2025-01-01T00:00+00:00"]), id="new-year",
        ),
        pytest.param(
            {"month": 2, "day": 29, "hour": 0, "minute": 0}, "2024-02-28T20:00+00:00", 360, 1,
            (["2024-02-28T21:00+00:00"], ["2024-02-29T00:00+00:00"]), id="leap-day",
        ),
        pytest.param(
            {"month": -2, "day": 1, "hour": 0, "minute": 0}, "2025-01-31T20:00+00:00", 360, 1,
            (["2025-01-31T21:00+00:00"], ["2025-02-01T00:00+00:00"]), id="negative-month",
        ),
        pytest.param(
            {"month": 1, "day": "1-1", "hour": 0, "minute": 0}, "2024-12-31T20:00+00:00", 360, 1,
            (["2024-12-31T21:00+00:00"], ["2025-01-01T00:00+00:00"]), id="day-range-at-new-year",
        ),
        pytest.param(
            {"month": "1-2", "day": 1, "hour": 0, "minute": 0}, "2024-12-31T20:00+00:00", 360, 1,
            (["2024-12-31T21:00+00:00"], ["2025-01-01T00:00+00:00"]), id="month-range-at-new-year",
        ),
        pytest.param(
            {"weekday": -2, "hour": 0, "minute": 0}, "2025-02-08T21:00+00:00", 2880, 1,
            (["2025-02-08T21:00+00:00"], ["2025-02-09T00:00+00:00"]), id="negative-weekday",
        ),
    ],
)
def test_cron_timezone(native, run_hooks, monkeypatch, settings, phase, tz, expected_index,
                       rules, start_utc, minutes, width, runs_utc):
    settings.TIME_ZONE = "UTC"
    settings.USE_TZ = True
    section = Section().master_process.set_cron_timezone(tz)
    add_cron = Mock(return_value=True)
    monkeypatch.setattr(uwsgi, "add_cron", add_cron)
    results = []

    @register_cron(**rules)
    def run():
        results.append(django_timezone.now())

    signum, *cron_args = add_cron.call_args.args
    start = datetime.fromisoformat(start_utc)
    run_hooks(section, "master-start")
    due = []

    for offset in range(minutes):
        instant = start + timedelta(minutes=offset)
        stamp = ctypes.c_long(int(instant.timestamp()))
        calendar = native.localtime(ctypes.byref(stamp))
        # uWSGI converts libc's zero-based month before checking a cron rule.
        calendar.contents.month += 1

        if native.uwsgi_cron_task_needs_execution(calendar, *cron_args):
            due.append(instant)

    run_hooks(section, phase)
    stamp = ctypes.c_long(int(start.timestamp()))
    calendar = native.localtime(ctypes.byref(stamp)).contents
    utc = start.astimezone(timezone.utc)
    assert (calendar.year + 1900, calendar.month + 1, calendar.day, calendar.hour, calendar.minute) == (
        utc.year, utc.month, utc.day, utc.hour, utc.minute,
    )

    with freezegun.freeze_time(start) as clock:

        for instant in due:
            clock.move_to(instant)
            Signal(signum).send()

    expected = [
        datetime.fromisoformat(stamp) + timedelta(minutes=offset)
        for stamp in runs_utc[expected_index]
        for offset in range(width)
    ]
    assert results == expected
    assert all(result.tzinfo == timezone.utc for result in results)
