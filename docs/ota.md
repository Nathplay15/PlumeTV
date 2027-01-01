# Updates

## The system and the apps

Once a day between 3 and 5, if nothing plays or records and nobody used
the box for 30 minutes, Debian's corrections are installed (`apt-get
upgrade`). A box that is unplugged at night does it in a quiet moment
after three days. A new kernel is used from the next restart. The
"automatic updates" setting turns this off.

## PlumeTV itself

A release contains `plumetv-bundle-<version>.tar.gz` (interface,
catalog, core, services), `SHA256SUMS` and, with a key,
`SHA256SUMS.sig`. The box looks once a day; Settings → Updates also
does it on demand.

Debian packages and system settings follow: `system/files/packages` and
`system/files/places` list what PlumeTV needs, for the image as for the
boxes already installed. After an update the box installs what it lacks
in the background, never during a film (`system/provision.py`).

1. The checksum must match, and the signature too when the image has a
   public key.
2. The current version is saved, then replaced. Any error restores it.
3. After the restart the *interface* must report within three minutes.
   Otherwise the box restarts, and the third failure brings the saved
   version back. The program that decides runs from
   `/usr/lib/plumetv`, which updates never touch. Without a TV
   connected nothing is concluded.

From a console: `sudo plumetvctl status|check|update|rollback|logs`.

## Signing (recommended before the first public release)

Without a key, updates are protected by HTTPS and the checksum only.

```bash
openssl genpkey -algorithm ed25519 -out plumetv-private.pem
openssl pkey -in plumetv-private.pem -pubout -out image/update-pubkey.pem
```

Commit the public file. Put the content of the private one in the
repository secret `PLUMETV_SIGNING_KEY`, keep a copy offline, and never
commit it. Images built after that refuse unsigned updates.

Version 0.2.0 cannot update to 0.3.0: its services were different and
its interface did not start. Flash the card again.
