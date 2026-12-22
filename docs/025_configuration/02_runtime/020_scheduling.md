# Scheduling

```python
from uwsgiconf.runtime.scheduling import register_timer_rb, register_cron

@register_timer_rb(10, repeat=2)
def repeat_twice():
    """This function will be called twice with 10 seconds interval
    (by default in in first available mule) using red-black tree based timer.

    """

@register_cron(day=-3, hour='10-18/2')
def do_something():
    """This will be run every 3rd day, from 10 till 18 every 2 hours."""

@register_cron(hour=-4, minute=0, tz="Europe/Moscow")
def run_in_moscow_time():
    """Run at midnight, 04:00, 08:00, 12:00, 16:00, and 20:00 Moscow time."""
```

Set `tz` to use a specific time zone for all schedule fields, including string
ranges and negative intervals. The schedule also applies to manually sent signals.

::: apidescribed: uwsgiconf.runtime.scheduling
