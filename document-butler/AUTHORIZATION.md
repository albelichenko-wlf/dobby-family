# Private authorization — separate from Calendar

No existing Calendar OAuth client, token, setup command or environment is reused or revoked. Do not run the Google Workspace generic setup.py.

1. In Google Cloud Console, preferably create a separate project named Dobby Document Butler. Enable Google Drive API and Google Sheets API. Configure the consent screen; if in Testing, add the privately configured account as a test user.
2. Create a NEW OAuth client of type Desktop app. Download its JSON privately. The helper rejects the existing Calendar client ID.
3. Transfer the downloaded file privately to the server, outside Git (for example ~/.hermes/document-butler-client.json), with mode 0600. Do not send the JSON or authorization callback in chat.
4. Use a private terminal on your computer to connect to the server with local port forwarding: ssh -L 8765:127.0.0.1:8765 YOUR_USUAL_SERVER_TARGET. Keep that connection open. The target must be your real normal SSH destination, not the literal placeholder.
5. In that private terminal set `DOBBY_DOCUMENT_ACCOUNT` to the intended account outside Git (do not paste it into chat or agent tools). The `.env.example` address is a rejected placeholder, not a usable configuration; scripts do not auto-load `.env`. Missing/malformed/placeholder settings stop before directory or token writes. Then run the Butler environment's Python with scripts/authorize.py --client-secret ~/.hermes/document-butler-client.json. Use the repository's isolated environment setup; never pip install into Hermes or the Calendar environment.
6. Open the URL printed in that private terminal in your local browser. Sign in with the exact account supplied privately through `DOBBY_DOCUMENT_ACCOUNT`. Consent should request only the per-file Drive scope, not Calendar, Gmail or full Drive. A Desktop client supports a loopback redirect; the SSH tunnel delivers it to the server without pasting codes.
7. The helper checks the Google account using Drive about, checks scopes and saves only ~/.hermes/document-butler/token.json with mode 0600. It refuses an existing token instead of overwriting it. No account identity or token success is assumed until this completes.

This scope also authorizes Sheets API operations for app-accessible spreadsheets. It does not grant access to arbitrary existing family files. It technically permits deletion of app-accessible files; Butler code must not offer deletion.

## No SSH tunnel: hidden full-redirect paste

Use this alternative when connecting through GCP browser SSH without local port
forwarding. It still uses a **Desktop client and HTTP loopback redirect**, never
an OOB redirect URI. Manual transport of the failed loopback URL is an operator
workaround; Google's documented listener-based flow remains the default. No live
consent or browser-SSH behavior has been verified by the offline tests.

1. Complete steps 1–3 above and set `DOBBY_DOCUMENT_ACCOUNT` privately as in step
   5. In an actual private SSH terminal, from `document-butler/`, run:

   ```bash
   .venv/bin/python scripts/authorize.py --manual-redirect --client-secret ~/.config/dobby/document-butler/oauth-client.json
   ```

   Use your separate client file's actual path if different. Do not run through
   an agent, recorded session, shared terminal, pipe, `tee`, or shell debug log.
   A TTY check cannot detect terminal recording or browser/session telemetry.
2. Open the printed Google authorization URL in your Mac browser, check the
   account and narrow per-file scope, and consent. The redirect goes to
   `http://127.0.0.1:8765/` on the **Mac**, not the server. No listener is started
   in this mode; a connection-refused page is expected. Use an unused local port
   (override `--port` if needed), not one serving another local app.
3. Copy the **entire redirected URL from the browser address bar**, including
   its query, and paste it only at `Paste the complete redirected URL (hidden):`
   in the still-running private SSH terminal. Press Enter; nothing should echo.
   Never paste it at a shell prompt, in chat, or into agent tools. Do not change
   the scheme, host, port, path, or query. A bare code is not accepted.
4. The helper validates the exact redirect and constant-time state, rejects
   malformed/duplicate/error callbacks, and exchanges the code using the same
   redirect URI and the in-memory S256 PKCE verifier. Only after the existing
   scope/refresh-token/account checks does it create the isolated 0600 token.
   It refuses redirected input/output and aborts rather than allowing getpass's
   echo fallback. Logging is disabled; callback, state and verifier are never
   written as pending state. No Calendar action is performed.
5. Each attempt is single-use, even on invalid input or an uncertain exchange
   failure. Exit and start a **new** authorization attempt after a failure; do
   not reuse a callback. Clear the clipboard and close the callback tab when
   finished. Browser history/clipboard retention is outside the helper's control.

If authorization fails, do not paste raw exception logs, URLs with codes, or tokens. Report only the visible safe error. No automatic revocation or cleanup is performed.

Official references:
- https://developers.google.com/workspace/sheets/api/scopes
- https://developers.google.com/workspace/drive/api/guides/api-specific-auth
- https://developers.google.com/identity/protocols/oauth2/native-app

This bundle has no verified live OAuth or Google writes. A separate Desktop OAuth client, private runtime account setting, explicit upload permission and completed private consent are prerequisites for a later live pilot.
