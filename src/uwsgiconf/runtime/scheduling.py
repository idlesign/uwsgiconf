from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from functools import partial
from zoneinfo import ZoneInfo

from .. import uwsgi
from ..exceptions import RuntimeConfigurationError
from ..typehints import Strint
from .signals import TypeTarget, _get_signal_decorator
from .task_utils import TaskChecker

TypeRegResult = Callable | bool


def register_timer(
        period: int,
        *,
        target: TypeTarget = None,
        checker: TaskChecker | None = None
) -> TypeRegResult:
    """Add timer.

    Can be used as a decorator:

        .. code-block:: python

            @register_timer(3)
            def repeat():
                do()

    :param int period: The interval (seconds) at which to raise the signal.

    :param target: Existing signal to raise or Signal Target to register signal implicitly.

        Available signal targets:

            * Mule / Farm / Signal object - run on a certain mule, farm or issue a signal.
            * ``workers``  - run the signal handler on all the workers
            * ``workerN`` - run the signal handler only on worker N
            * ``worker``/``worker0`` - run the signal handler on the first available worker
            * ``active-workers`` - run the signal handlers on all the active [non-cheaped] workers

            * ``mules`` - run the signal handler on all the mules
            * ``muleN`` - run the signal handler on mule N
            * ``mule``/``mule0`` - run the signal handler on the first available mule

            * ``spooler`` - run the signal on the first available spooler
            * ``farmN/farm_XXX``  - run the signal handler in the mule farm N or named XXX

    :param checker: TaskChecker to be used for task execution requirements checking.

    :raises ValueError: If unable to add timer.

    """
    return _get_signal_decorator(
        callback=lambda sig: uwsgi.add_timer(int(sig), period),
        target=target,
        checker=checker or TaskChecker(),
    )


def register_timer_rb(
        period: int,
        *,
        repeat: int | None = None,
        target: TypeTarget = None,
        checker: TaskChecker | None = None
) -> TypeRegResult:
    """Add a red-black timer (based on black-red tree).

        .. code-block:: python

            @register_timer_rb(3)
            def repeat():
                do()

    :param period: The interval (seconds) at which the signal is raised.

    :param repeat: How many times to send signal. Will stop after ther number is reached.
        Default: None - infinitely.

    :param target: Existing signal to raise or Signal Target to register signal implicitly.

        Available signal targets:

            * Mule / Farm / Signal object - run on a certain mule, farm or issue a signal.
            * ``workers``  - run the signal handler on all the workers
            * ``workerN`` - run the signal handler only on worker N
            * ``worker``/``worker0`` - run the signal handler on the first available worker
            * ``active-workers`` - run the signal handlers on all the active [non-cheaped] workers

            * ``mules`` - run the signal handler on all the mules
            * ``muleN`` - run the signal handler on mule N
            * ``mule``/``mule0`` - run the signal handler on the first available mule

            * ``spooler`` - run the signal on the first available spooler
            * ``farmN/farm_XXX``  - run the signal handler in the mule farm N or named XXX

    :param checker: TaskChecker to be used for task execution requirements checking.

    :raises ValueError: If unable to add timer.

    """
    return _get_signal_decorator(
        callback=lambda sig: uwsgi.add_rb_timer(int(sig), period, repeat or 0),
        target=target,
        checker=checker or TaskChecker(),
    )


def register_timer_ms(
        period: int,
        *,
        target: TypeTarget = None,
        checker: TaskChecker | None = None
) -> TypeRegResult:
    """Add a millisecond resolution timer.

        .. code-block:: python

            @register_timer_ms(300)
            def repeat():
                do()

    :param period: The interval (milliseconds) at which the signal is raised.

    :param target: Existing signal to raise or Signal Target to register signal implicitly.

        Available signal targets:

            * Mule / Farm / Signal object - run on a certain mule, farm or issue a signal.
            * ``workers``  - run the signal handler on all the workers
            * ``workerN`` - run the signal handler only on worker N
            * ``worker``/``worker0`` - run the signal handler on the first available worker
            * ``active-workers`` - run the signal handlers on all the active [non-cheaped] workers

            * ``mules`` - run the signal handler on all the mules
            * ``muleN`` - run the signal handler on mule N
            * ``mule``/``mule0`` - run the signal handler on the first available mule

            * ``spooler`` - run the signal on the first available spooler
            * ``farmN/farm_XXX``  - run the signal handler in the mule farm N or named XXX

    :param checker: TaskChecker to be used for task execution requirements checking.

    :raises ValueError: If unable to add timer.

    """
    return _get_signal_decorator(
        callback=lambda sig: uwsgi.add_ms_timer(int(sig), period),
        target=target,
        checker=checker or TaskChecker(),
    )


def __check_skip_task(
        check_funcs: Iterable[Callable[[datetime], bool]],
        day_checks: list[Callable[[datetime], bool]],
        tz: timezone | ZoneInfo,
) -> bool:
    now = datetime.now(tz=timezone.utc)
    local_time = now.astimezone(tz)

    if not all(func(local_time) for func in check_funcs):
        return True

    return bool(day_checks) and not any(func(local_time) for func in day_checks)


def __check_date(now: datetime, attr: str, target_range: set[int]) -> bool:
    attr = getattr(now, attr)

    if callable(attr):  # E.g. weekday.
        attr = attr()

    return attr in target_range


def __expand_cron_rule(rule: Strint, values: range) -> set[int]:
    """Expand string ranges and negative cron rules into matching values."""
    if isinstance(rule, str):
        bounds, _, step = rule.partition("/")
        step = int(step) if step else 1
        start, _, end = bounds.partition("-")

        if not (start and end):
            raise RuntimeConfigurationError(
                "String cron rule without a range is not supported. Use integer notation.")

        return set(range(int(start), int(end) + 1, step))

    if rule >= 0:
        return {rule}

    # Negative rules match values divisible by their absolute value.
    step = abs(rule)
    return {value for value in values if value % step == 0}


def register_cron(
        *,
        weekday: Strint = None,
        month: Strint = None,
        day: Strint = None,
        hour: Strint = None,
        minute: Strint = None,
        tz: str | None = None,
        target: TypeTarget = None,
        checker: TaskChecker | None = None,
) -> TypeRegResult:
    """Adds cron. The interface to the uWSGI signal cron facility.

    .. code-block:: python

        # Every 3 hours. Don't run if env var NO_RUN_TASK=1
        @register_cron(hour=-3, checker=TaskChecker(env='NO_RUN_TASK'))
        def repeat():
            do()

    .. note:: Arguments work similarly to a standard crontab,
        but instead of "*", use -1,
        and instead of "/2", "/3", etc. use -2 and -3, etc.

    .. note:: Periods - rules like hour='10-18/2' (from 10 till 18 every 2 hours) - are allowed,
        but they are emulated by uwsgiconf. Use strings to define periods.

        Keep in mind, that your actual function will be wrapped into another one, which will check
        whether it is time to call your function.

    :param weekday: Day of the week number. Defaults to `each`.
        0 - Sunday  1 - Monday  2 - Tuesday  3 - Wednesday
        4 - Thursday  5 - Friday  6 - Saturday

    :param month: Month number 1-12. Defaults to `each`.

    :param day: Day of the month number 1-31. Defaults to `each`.

    :param hour: Hour 0-23. Defaults to `each`.

    :param minute: Minute 0-59. Defaults to `each`.

    :param tz: Optional time zone for the schedule, such as `Europe/Moscow`.
        When set, all schedule fields use this time zone. If omitted, numeric
        fields use the uWSGI master process's local time and string ranges use UTC.

    :param target: Existing signal to raise or Signal Target to register signal implicitly.

        Available signal targets:

            * Mule / Farm / Signal object - run on a certain mule, farm or issue a signal.
            * ``workers``  - run the signal handler on all the workers
            * ``workerN`` - run the signal handler only on worker N
            * ``worker``/``worker0`` - run the signal handler on the first available worker
            * ``active-workers`` - run the signal handlers on all the active [non-cheaped] workers

            * ``mules`` - run the signal handler on all the mules
            * ``muleN`` - run the signal handler on mule N
            * ``mule``/``mule0`` - run the signal handler on the first available mule

            * ``spooler`` - run the signal on the first available spooler
            * ``farmN/farm_XXX``  - run the signal handler in the mule farm N or named XXX

    :param checker: TaskChecker to be used for task execution requirements checking.

    :raises ValueError: If unable to add cron rule.

    """
    cron_args = {}
    check_date_funcs = []
    day_checks = []

    match_either_day = isinstance(day, int) and day >= 0 and isinstance(weekday, int) and weekday >= 0

    fields = (
        ("minute", minute, range(60)),
        ("hour", hour, range(24)),
        ("day", day, range(1, 32)),
        ("month", month, range(1, 13)),
        ("weekday", weekday, range(7)),
    )
    for name, value, values in fields:
        rule = -1 if value is None else value
        is_range = isinstance(rule, str)
        # Without tz, use a wildcard in uWSGI for string ranges.
        cron_args[name] = -1 if is_range and tz is None else rule

        if not is_range and (tz is None or rule == -1):
            continue

        now_attr_name = name
        period_range = __expand_cron_rule(rule, values)

        if name == "weekday":
            # Special case for weekday indexes: swap uWSGI Sunday 0 for ISO Sunday 7.
            now_attr_name = "isoweekday"
            if 0 in period_range:
                period_range.discard(0)
                period_range.add(7)

        # With tz, check the calendar in the schedule's local time.
        # Preserve uWSGI's OR semantics for exact day-of-month and weekday rules.
        check = partial(__check_date, attr=now_attr_name, target_range=period_range)
        if match_either_day and name in ("day", "weekday"):
            day_checks.append(check)
        else:
            check_date_funcs.append(check)

    zone: timezone | ZoneInfo = timezone.utc
    if tz is not None:
        zone = ZoneInfo(tz)
        cron_args["tz"] = tz

    should_skip = None
    if check_date_funcs or day_checks:
        should_skip = partial(__check_skip_task, check_funcs=check_date_funcs, day_checks=day_checks, tz=zone)

    def add_cron(sig):
        if tz is not None:
            return uwsgi.add_cron(int(sig), -1, -1, -1, -1, -1)
        return uwsgi.add_cron(int(sig), *cron_args.values())

    return _get_signal_decorator(
        callback=add_cron,
        target=target,
        checker=checker or TaskChecker(),
        params_hint=cron_args,
        should_skip=should_skip,
        signal_callback=add_cron if tz is not None else None,
    )
