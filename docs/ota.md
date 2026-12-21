# PlumeTV OTA updates

PlumeTV updates itself over the air from **GitHub Releases**
(`Nathplay15/PlumeTV`). Settings → Updates shows the current
version, the channel (**stable** ignores pre-releases,
**prerelease** takes the newest), an automatic-check toggle and
"Check for updates now".

## What updates, and how

| Layer | Mechanism |
|---|---|
| Interface, catalog, apps, system backends | OTA bundle (below) |
| Debian packages (mpv, ffmpeg, BlueZ…) | `apt` security updates |
| Full SD image / kernel | Reflash for now; A/B partitions are roadmap |

A release ships `plumetv-bundle-<version>.tar.gz` (shell, catalog,
apps, system, tools, VERSION), `SHA256SUMS`, and optionally
`SHA256SUMS.sig`. `tools/make_ota_bundle.py` builds them;
`PLUMETV_SIGNING_KEY=/path/key.pem` adds the detached OpenSSL
signature.

## Safety model (`system/ota.py`, unit-tested)

1. **Checksum is mandatory** — a bundle not listed in `SHA256SUMS`
   or with a mismatched SHA-256 is refused.
2. **Signature is mandatory when a public key is installed** at
   `/etc/plumetv/update-pubkey.pem`: missing/invalid
   `SHA256SUMS.sig` refuses the update. Without a key the update is
   checksum-only and reported as unsigned — install the key before
   the first public release.
3. **Backup before swap**: the current bundle is copied to
   `/var/lib/plumetv/ota/backup`, components are swapped with
   `rename()`, and any failure restores the backup immediately.
4. **Boot health / repair mode**: after an update the new bundle
   must prove health within 3 boots (`plumetv-health.service`);
   repeated unhealthy boots restore the backup automatically.
5. **No downgrades** through the update channel; rollback is a
   separate explicit operation (`plumetvctl ota-rollback`).
6. Tar extraction refuses absolute paths, `..` traversal and links.

Daily check: `plumetv-ota-check.timer`. Manual:
`python3 /opt/plumetv/system/cli.py ota-status|ota-check|ota-apply|ota-rollback`.

## Remaining / not yet validated

- No A/B partitions or bootloader slot switching yet (image work,
  needs real-hardware validation, Pi Zero first).
- The signing key ceremony (generation, storage, pubkey baked into
  the image) must happen before the first signed release.
- The release workflow must upload the bundle assets on tags.
  Workflow files cannot be pushed by automation; apply this step in
  `.github/workflows/build-images.yml` via the GitHub web UI:

```yaml
      - name: Build OTA bundle
        if: startsWith(github.ref, 'refs/tags/v')
        run: python3 tools/make_ota_bundle.py
      - name: Upload OTA bundle to release
        if: startsWith(github.ref, 'refs/tags/v')
        uses: softprops/action-gh-release@v2
        with:
          files: |
            dist/plumetv-bundle-*.tar.gz
            dist/SHA256SUMS
            dist/SHA256SUMS.sig
```

  (Run it in one matrix job only, or accept duplicate uploads of the
  identical bundle from both profiles.)
