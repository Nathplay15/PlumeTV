# NAS Discovery (SMB/NFS) — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/nas-discovery.json`](../../catalog/apps/nas-discovery.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Share list demo: discovered SMB/NFS shares with protocol badges.
- **Roadmap (installed package)**: Avahi/mDNS browsing backend, credential vault, mount management (autofs), Wake-on-LAN for sleeping NAS.
