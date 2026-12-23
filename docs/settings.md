# Settings

Network, display, sound, personalisation, remotes and devices,
profiles, accessibility, language, system, updates, about.

Values, defaults and limits are in `system/state.py`. A setting only
exists when something reads it. Data lives in `/var/lib/plumetv`;
passwords and keys are in a separate file readable by root only and
are never part of a backup.

## Children

Under Profiles, once a kids profile exists: time per day and bedtime
(until 6:00). When it is over, what plays stops and a page offers 30 more
minutes with the parental code. Without a parental code a child can
change these settings. Sound or video sent from a phone (cast, AirPlay)
is not counted.
