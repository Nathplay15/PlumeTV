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

The plug can be pulled at any moment. The update is noted on the card
before the first folder moves; a start that finds this note brings the
saved version back at once. `test_plug_pulled_during_an_update` stops the
update at each of its steps and starts the box again.

From a console: `sudo plumetvctl status|check|update|rollback|logs`.

## Signing

Without a key, updates are protected by HTTPS and the checksum: whoever
enters the GitHub account could send anything to every box. With a key,
a box refuses what its owner did not sign.

1. Open [signing-key.html](signing-key.html) in a browser, from a copy on
   your computer. It makes the two halves and sends nothing.
2. The private half goes into the repository secret
   `PLUMETV_SIGNING_KEY`, and into a password manager. Never commit it.
3. The public half becomes `system/files/update-pubkey.pem`.

The first release that holds the public half installs it on the boxes
already in use. From the next one on, they only accept signed updates.
The release build stops when the secret is missing or is not the other
half of the public file.

To change the key: put both public halves in the file, the new one and
the old one, for one release still signed with the old one. Then change
the secret and remove the old half. If the private half is lost and the
secret too, every card has to be written again.

Version 0.2.0 cannot update to 0.3.0: its services were different and
its interface did not start. Flash the card again.
