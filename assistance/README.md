# Bimmhacks Remote Assistance

A customer and one technician can review a three-question checklist together. The portal is a
standalone website. It works without the desktop installer and without a car. There is no file
transfer, remote desktop, ENET connection, command execution or vehicle control.

## Try it locally

Use Python 3.12 or newer and a current Chrome or Edge browser with a built-in,
non-syncing platform authenticator. On Windows, choose Windows Hello on the technician laptop
if it offers a device-bound credential. Synced passkeys and external authenticators are rejected.

From the extracted portal folder (or the repository's `assistance` folder), run in PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe portal.py --enroll
```

On Linux or macOS use `python3 -m venv .venv` and replace the Windows Python path with
`.venv/bin/python`. Platform authenticator support varies. Use a compatible technician device
or run the browser test with its isolated virtual authenticator.

1. On the technician laptop open **http://localhost:8765/enroll**. Enter the private setup code
   from the server terminal within ten minutes. Keep this code private. It is never the customer's
   nine-digit number. Enroll once. Leave the server running.
2. Open **http://localhost:8765/** in a second browser window as the customer. Choose your answers,
   then select **Create number**. No answers have left the customer page yet.
3. In **http://localhost:8765/technician**, enter the number and select **Request approval**.
   Verify your identity on the enrolled laptop.
4. Select **Deny** on the customer page. Both pages should disconnect. Repeat with a new number and
   select **Accept and share**. Check that the three answers appear and try sending one suggestion.
5. Select **End session** on either page. Stop the server with Ctrl+C. For subsequent runs leave off
   `--enroll`. A local test credential belongs to localhost. Use a separate server profile and
   credential for a public deployment.

## Using it with customers

The default server is local to the machine running it. A remote customer needs an HTTPS site on
a domain you operate. For the public installation, use one dedicated service account, one persistent
home directory and **one running portal process**. From that account's terminal run the following,
replacing the example origin with your actual site.

```sh
.venv/bin/python portal.py --origin https://support.example.org --enroll
```

Use a TLS-terminating web server on the same host for this dedicated site. Preserve the original
Host and Origin, support WebSocket upgrades on `/session`, and direct the site to the portal's
loopback listener at 127.0.0.1:8765. Limit connections and request rates at the web server.
Use the default HTTPS port and a valid certificate. Keep the loopback listener private.
Use only one instance because the live session and its exclusive reservation are held in memory.

Visit the HTTPS site's `/enroll` page on your technician laptop and use the terminal code.
On restart, use the same origin and omit `--enroll`. The administrator controls the site and
the initial enrollment secret. Protect both. After setup the public registration page cannot
replace the pinned credential. If the laptop is lost, stop the service, archive the old pin
outside its state directory, and enroll a new credential using a new one-time code.

Customers can open the site directly, or choose **Remote Assistance** in the Bimmhacks desktop
app and enter the HTTPS origin. Technicians choose **Technician portal** in the same tab.
For a prefilled address set `BIMMHACKS_ASSISTANCE_URL` or put just the public origin on one line
in `installer/assistance-url.txt` before distributing the desktop app. The environment setting
takes precedence. Never put a code, credential or personal data in either place.

## Boundaries and privacy

- A private number lasts five minutes. Only a request authenticated by the registered platform
  credential consumes it. Multiple visitors can wait, but only one pending request or approved
  session can exist. The customer has 90 seconds to approve or deny.
- The technician confirms their identity each time. WebAuthn binds access to the registered
  credential and checks the single-device and backup flags. This relies on the platform provider.
  It is not hardware attestation of a particular laptop serial number.
- Approval sends a snapshot of the customer's choices for cable connected, car detected in the
  app and backup visible. The technician can return only preset suggestions. No free text is
  transmitted. The service can see those choices and connection metadata. It does not save
  session content. Your HTTPS host may log connection metadata.
- Either person can disconnect. The server also ends the session on a detected connection loss
  or after 20 minutes. A network failure may take a heartbeat interval to detect. There is no
  automatic reconnection. Refreshing the browser requires starting over.
- The only persistent application state is the WebAuthn origin, public key, credential ID and
  verification counter in `~/.bimmhacks/assistance-device.json`. Protect that directory from edits.
  The technician's private credential stays with the authenticator.

## Tests

Run `python test_portal.py` with the portal dependencies installed. The optional two-browser
integration test requires Playwright and Chromium. Stop any local portal first. The test binds
only to loopback, uses a temporary credential and removes its state on exit.

```sh
python -m pip install playwright
python -m playwright install chromium
python test_browser.py
```
