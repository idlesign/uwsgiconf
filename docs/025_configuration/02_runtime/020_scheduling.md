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

# Add to your Django project's uwsgicfg.py.
from django.conf import settings

tz = "Europe/Moscow"

# Hooks use the cron time zone in the master, workers and mules.
main = section.main_process
main.set_hook("master-start", [f"putenv:TZ={tz}", "call:tzset"])
main.set_hook("post-fork", [f"putenv:TZ={tz}", "call:tzset"])
main.set_hook("as-mule", [f"putenv:TZ={tz}", "call:tzset"])
```

::: apidescribed: uwsgiconf.runtime.scheduling
