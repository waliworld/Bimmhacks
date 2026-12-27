# Bimmhacks Recovery 1.32.0

This download contains the standalone offline comparison app, the Windows support guide and the optional technician portal. The source update for existing Bimmhacks 1.31.0 checkouts is included separately.

## Check two exports

1. Extract the entire archive. Use Python 3.10 or later with Tk. On Windows, double-click **Compare backups.pyw**. Alternatively, run `python installer/backup_compare.py` from the extracted folder.
2. Select your original backup, then the current backup. For BimmerUtility, extract the two NCD files for the same module from the original and post-restart exports.
3. Choose **Compare files**. The app checks the CAFD identifier, version, record checksums and counts, and coding values. It reports any changed, missing or additional blocks. One file without a declared record count leaves the check incomplete.

NCD files carry no VIN. Confirm both exports belong to the same vehicle. For other types of files the checker compares raw bytes. Two different ZIP files can contain the same coding data.

The checker stays offline. It cannot establish what is currently on your car, authorize a restore, change firmware or unlock a controller.

![Backup comparison with sample data](Preview.png)

## Support

Customers can open **Bimmhacks-Windows-Setup.html** in a browser. For a hosted check-in, the technician must supply the HTTPS portal address. See [technician setup](assistance/README.md) for details. A portal number only shares checklist information when the customer approves.

## Source update for the main application

The included source patch updates the existing desktop and Pocket interfaces, read-only checks and support pages. It was verified against the unmodified Bimmhacks 1.31.0 source tree at commit `78a979d`. This recovery download is independent of the full installer build.

From a clean source checkout at that revision, use Git to check the source update and apply it. Substitute the actual path of your downloaded source patch.

```sh
git apply --check /path/to/Bimmhacks-1.31.0-to-1.32.0.patch
git apply /path/to/Bimmhacks-1.31.0-to-1.32.0.patch
```

If the check fails, stop and check your source revision. In the updated app, **One-click → Backup & restore → Compare files** opens the checker. When automatic restore or a required Store dependency is unavailable, the app offers a backup-only run. No other selected steps run when you accept.

## Check the standalone code

Run `python installer/tests/test_backup_compare.py`. These tests use synthetic data and require no vehicle.
