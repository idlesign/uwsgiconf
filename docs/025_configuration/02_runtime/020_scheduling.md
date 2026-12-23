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
app_tz = settings.TIME_ZONE

# Time zone for string ranges.
section.env("UWSGICONF_CRON_TZ", tz, update_local=True)

# Hooks use the cron time zone in the master and Django's time zone in workers and mules.
main = section.main_process
main.set_hook("master-start", [f"putenv:TZ={tz}", "call:tzset"])
main.set_hook("post-fork", [f"putenv:TZ={app_tz}", "call:tzset"])
main.set_hook("as-mule", [f"putenv:TZ={app_tz}", "call:tzset"])

@register_cron(hour=13, minute=0)
def run_daily():
    """This will be run daily at 13:00 in the master's time zone."""

@register_cron(hour="10-18/2", minute=0)
def run_during_day():
    """This will be run from 10:00 till 18:00 every 2 hours in the cron time zone."""
```

::: apidescribed: uwsgiconf.runtime.scheduling
