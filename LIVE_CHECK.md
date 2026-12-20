# Live checks on Windows

Run Check_Live.bat in the extracted kal-subah folder. Leave the window open until it says Report saved. A complete run can take several minutes. Parent_Check.json will appear beside this file. The report includes counts, source errors, public MAMS links and AWS readiness. It excludes credentials, family profiles, email addresses and account numbers. The check uses a new temporary database, reads public circulars, checks AWS sign-in and SES status if available, and never sends mail, invokes Bedrock or publishes instructions.

A missing circular can have a second row with the same number and date. The checker reports an alternate only if that other file was collected. Keep the gap open until you can establish what the missing file contained. A successful collection is only a first step. See PARENT_PILOT.md for release checks.

Run Preview_Parents.bat to try the updated interface separately. Close the old preview first to reuse port 8766 and saved profiles. The preview uses an isolated copy and does not import temporary live-check data. MAMS usual hours are a dated reference from https://agrasenschool.com/contact_details.php. They cannot establish term dates, holidays, teaching weekdays or exam schedules.
