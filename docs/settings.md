# Settings

Network, display, sound, personalisation, remotes and devices,
profiles, accessibility, language, system, updates, about.

Values, defaults and limits are in `system/state.py`. A setting only
exists when something reads it. Data lives in `/var/lib/plumetv`;
passwords and keys are in a separate file readable by root only and
are never part of a backup.
