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

# Cron time zone

# In uwsgicfg.py. Workers and mules use UTC.
section.master_process.set_cron_timezone("Europe/Moscow")

@register_cron(hour=13, minute=0)
def run_in_moscow():
    """This will be run daily at 13:00 Moscow time (10:00 UTC)."""
```

::: apidescribed: uwsgiconf.runtime.scheduling
