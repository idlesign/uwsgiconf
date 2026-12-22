from datetime import datetime, timedelta
from os import environ
from unittest.mock import Mock
from zoneinfo import ZoneInfoNotFoundError

import freezegun
import pytest

from uwsgiconf import uwsgi
from uwsgiconf.exceptions import RuntimeConfigurationError
from uwsgiconf.runtime import scheduling
from uwsgiconf.runtime.mules import Farm, Mule
from uwsgiconf.runtime.scheduling import register_cron, register_timer, register_timer_ms, register_timer_rb
from uwsgiconf.runtime.signals import REGISTERED_SIGNALS, Signal
from uwsgiconf.runtime.task_utils import TaskChecker


def test_timers():

    results = []

    mule = Mule(10)
    farm = Farm('myfa')

    @register_timer(20, target=mule)
    def timer_1():
        results.append('timer')

    @register_timer_rb(3, target=farm)
    def timer_2():
        results.append('rb')

    @register_timer_ms(200)
    def timer_3():
        results.append('ms')

    environ['UWSGICONF_SKIP_TASK_TIMER_NO_RUN'] = '1'

    @register_timer(2, target=farm)
    def timer_no_run():
        results.append('timernorun')

    # check seamless function execution
    timer_1()
    timer_2()
    timer_3()
    timer_no_run()  # won't run due to the flag in environ (see above)

    assert results == ['timer', 'rb', 'ms']

    # check targets
    signals = REGISTERED_SIGNALS
    assert signals[0].target == 'mule10'
    assert signals[1].target == 'farm_myfa'
    assert signals[2].target == 'worker'


@freezegun.freeze_time('2025-02-05 15:00:00')
def test_cron(monkeypatch):

    add_cron = Mock(return_value=True)
    monkeypatch.setattr(uwsgi, "add_cron", add_cron)
    results = []

    @register_cron(hour=-3, minute=0)
    def fire1(sig):
        results.append('fire1')

    add_cron.assert_called_once_with(0, 0, -3, -1, -1, -1)

    with pytest.raises(RuntimeConfigurationError, match='String cron rule without a range'):
        register_cron(hour='-%s/2')

    @register_cron(hour='15-18/2', weekday='0-6')
    def runnable1():  # run without passing signal number
        results.append('runnable1')

    @register_cron(hour='15-18')
    def runnable2():
        results.append('runnable2')

    @register_cron(hour='12-14')
    def not_runnable(sig):
        results.append('not_runnable')

    sig = Signal(0)

    @register_cron(target=sig)
    def fire2():
        results.append('fire2')

    fire1(0)
    sig.send()
    runnable1(0)
    runnable2()
    not_runnable(0)

    assert results == ['fire1', 'fire2', 'runnable1', 'runnable2']


@freezegun.freeze_time('2025-02-05 15:00:00')
def test_cron_zeros():

    results = []
    @register_cron(minute=0)
    def fire_zero():
        results.append('fire_zero')

    signals = REGISTERED_SIGNALS
    assert len(signals) == 1
    assert signals[0].func.params_hint == {'day': -1, 'hour': -1, 'minute': 0, 'month': -1, 'weekday': -1}


@pytest.mark.parametrize(
    ("tz", "rules", "run_at_utc", "skip_at_utc"),
    [
        pytest.param(
            "Europe/Moscow", {"hour": 9, "minute": 0},
            "2025-02-05 06:00:42", "2025-02-05 09:00", id="moscow",
        ),
        pytest.param(
            "Europe/Moscow", {"hour": -4, "minute": 0},
            "2025-02-05 05:00", "2025-02-05 04:00", id="interval",
        ),
        pytest.param(
            "Europe/Moscow", {"hour": -4, "minute": 0},
            "2025-02-04 21:00", "2025-02-05 00:00", id="interval-at-local-midnight",
        ),
        pytest.param(
            "Europe/Moscow", {"hour": -13},
            "2025-02-05 10:37", "2025-02-05 11:37", id="any-minute-in-matching-hour",
        ),
        pytest.param(
            "Europe/Moscow", {"hour": "9-18/2", "minute": 0, "weekday": "0-0"},
            "2025-02-09 06:00", "2025-02-09 07:00", id="range",
        ),
        pytest.param(
            "Europe/Moscow", {"month": 2, "day": 10, "weekday": 7, "hour": 0, "minute": 0},
            "2025-02-08 21:00", "2025-02-10 21:00", id="local-sunday",
        ),
        pytest.param(
            "Europe/Moscow", {"day": 10, "weekday": 7},
            "2025-02-09 21:37", "2025-02-10 21:37", id="day-of-month-or-weekday",
        ),
        pytest.param(
            "Europe/Moscow", {"day": -2, "weekday": 7},
            "2025-02-15 21:00", "2025-02-08 21:00", id="day-interval-and-weekday",
        ),
        pytest.param(
            "Europe/Moscow", {"weekday": -2, "hour": 0, "minute": 0},
            "2025-02-08 21:00", "2025-02-09 21:00", id="weekday-interval",
        ),
        pytest.param(
            "Europe/Moscow", {"month": 1, "day": 1, "hour": 0, "minute": 0},
            "2024-12-31 21:00", "2025-01-01 21:00", id="local-new-year",
        ),
        pytest.param(
            "Asia/Kathmandu", {"hour": 9, "minute": 0},
            "2025-02-05 03:15", "2025-02-05 03:00", id="fractional-offset",
        ),
        pytest.param(
            "Europe/Berlin", {"hour": 9, "minute": 0},
            "2025-02-05 08:00", "2025-02-05 07:00", id="winter",
        ),
        pytest.param(
            "Europe/Berlin", {"hour": 9, "minute": 0},
            "2025-08-05 07:00", "2025-08-05 08:00", id="summer",
        ),
    ],
)
def test_cron_tz(monkeypatch, tz, rules, run_at_utc, skip_at_utc):
    add_cron = Mock(return_value=True)
    monkeypatch.setattr(uwsgi, "add_cron", add_cron)
    clock = Mock()
    monkeypatch.setattr(scheduling, "datetime", clock)

    @register_cron(tz=tz, **rules)
    def run():
        return "ran"

    signum, = REGISTERED_SIGNALS
    add_cron.assert_called_once_with(signum, -1, -1, -1, -1, -1)
    assert run.params_hint == {
        "minute": -1,
        "hour": -1,
        "day": -1,
        "month": -1,
        "weekday": -1,
        **rules,
        "tz": tz,
    }

    clock.now.return_value = datetime.fromisoformat(f"{run_at_utc}+00:00")
    assert run() == "ran"

    clock.now.return_value = datetime.fromisoformat(f"{skip_at_utc}+00:00")
    assert run() is None


def test_cron_invalid_tz():
    with pytest.raises(ZoneInfoNotFoundError, match="Invalid/Zone"):
        register_cron(tz="Invalid/Zone")

    assert not REGISTERED_SIGNALS


def test_cron_tz_daily_runs(monkeypatch):
    add_cron = Mock(return_value=True)
    monkeypatch.setattr(uwsgi, "add_cron", add_cron)
    clock = Mock()
    monkeypatch.setattr(scheduling, "datetime", clock)
    sig = Signal()
    runs_utc = []

    @register_cron(hour=-13, minute=0, tz="Europe/Moscow", target=sig)
    def run():
        runs_utc.append(clock.now.return_value)

    start_utc = datetime.fromisoformat("2025-02-04T21:00+00:00")
    for offset in range(24 * 60):
        clock.now.return_value = start_utc + timedelta(minutes=offset)
        sig.send()

    add_cron.assert_called_once_with(int(sig), -1, -1, -1, -1, -1)
    assert runs_utc == [start_utc, datetime.fromisoformat("2025-02-05T10:00+00:00")]


@freezegun.freeze_time("2025-02-05 06:00+00:00")
def test_cron_tz_signal(monkeypatch):
    add_cron = Mock(return_value=True)
    monkeypatch.setattr(uwsgi, "add_cron", add_cron)
    checker = TaskChecker()
    sig = Signal(17)
    results = []

    @register_cron(hour=9, tz="Europe/Moscow", target=sig, checker=checker)
    def run():
        results.append("ran")

    @register_cron(hour=9, tz="UTC", checker=checker)
    def skip():
        results.append("skipped")

    sig.send()
    skip()

    add_cron.assert_any_call(17, -1, -1, -1, -1, -1)
    assert results == ["ran"]
