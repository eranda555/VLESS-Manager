# Developer guide

## Work from a clone

Set up the virtual environment from the root README. Use a credential-free test template in tests; keep the private production template ignored. Locate the GUI entry in `main.py`, auxiliary Qt forms in `app_pages.py`, and the helper operation allowlist in `vpn_system.py`.

For a new profile option, first read the official Xray schema. Design the import validation, representation, JSON transformation and round-trip test together. Add the option to the privileged profile schema only when the helper can safely validate and apply it. Run installed Xray in test mode with synthetic credentials.

## Make one change at a time

1. Identify the module and boundary to change.
2. Add or extend a test that reproduces the requirement.
3. Implement it in the narrowest layer with a meaningful error.
4. Run the suite and inspect the GUI state or generated artifact.
5. Update the separate user guide and technical lessons when behavior changes.

The GUI keeps one worker active at a time. Long operations belong on a worker. Qt widgets belong to the GUI thread. Privileged routines take fixed service actions and controlled data. Keep these boundaries when extending features.

## Build and review a release

```bash
bash install-ubuntu.sh --build-only
dpkg-deb --info dist/vless-manager_0.2.1_all.deb
dpkg-deb --contents dist/vless-manager_0.2.1_all.deb
```

Review the package file list before distributing a build. The `.deb` carries the app, launcher, icon, and helper. Distribute the guides separately from `docs/`. Build the PDF from Markdown with `python3 docs/build_guide.py` in an environment containing ReportLab. Use `--screenshots` to include credential-free local images. Bump the package version for an update and install with APT on a disposable target for a complete install test.
