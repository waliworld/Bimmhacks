# Bimmhacks 1.33.0 desktop update

This download updates the Bimmhacks desktop app already on your computer. It supports unmodified
1.32.1 and 1.33.0 preview installations. You keep the same application, settings, and saved vehicle data.

## Update the app

1. Close Bimmhacks. Extract the entire ZIP into a separate folder.
2. On Windows, double-click **Update Bimmhacks.cmd**. On macOS or Linux, open a terminal in the extracted
   folder and run `python3 "Update Bimmhacks.pyw"`. Use your existing Python 3 installation with Tk.
3. Choose the existing Bimmhacks desktop folder containing `installer`. Check the folder and version in
   the confirmation window, then select **OK**.
4. Reopen your usual Bimmhacks app. Look for **v1.33.0** beside the logo and **View faults** in One-click.

The update is local. It never connects to a vehicle or downloads software. The ZIP contains desktop changes
and a guide. It cannot install the app from scratch, update a Pocket box, or upgrade the standalone Recovery viewer.

![Desktop version and One-click panel](Desktop.png)

## Changes

- Fixed a startup freeze at some screen scales and improved wrapping in all eight tabs.
- Added **View faults** for existing head-unit backups. The viewer accepts TXT and JSON reports, hides
  full VINs and checks that both scans belong to the same vehicle and module.
- Improved original-backup protection, file integrity checks and the messages that distinguish an incomplete
  backup from a verified recovery.
- Added **DME Services** with official BMW service information. It provides no DME unlock or new vehicle authorization.

![Example reports using simulated data](OBD-Reports.png)

## If the update stops

The updater checks program files before replacing anything. If a file is missing or modified, check the
selected folder and keep your existing copy. A failed replacement triggers automatic rollback. When the
update succeeds, the dialog shows a backup folder beginning with `Desktop-backup-1.33.0-`.
To undo an update, close the app and copy the saved files back to their original relative paths. The file
`Added files.txt` lists new files without previous copies. Keep any files you later customized.

Desktop source revision `6e7c3c8`. The release tag contains only the desktop update.
