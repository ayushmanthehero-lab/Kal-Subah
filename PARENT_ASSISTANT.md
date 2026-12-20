# Kal Subah 1.6.1 | Public school pilot

## Start on Windows

Extract the ZIP into a new folder. Stop the old preview with Ctrl+C so the new one can reuse port 8765 and your saved profiles. Use a trusted computer. The loopback preview has local reviewer access.

Double-click one launcher.

- Start_Checked_Parents.bat runs the public collector, Windows OCR, automatic local review, publication and parent lookup without Bedrock. Start here.
- Start_Ergo_Parents.bat adds paid Bedrock answers when needed. Checked facts can still be answered directly.
- Start_Automatic_Ergo.bat also starts paid document extraction automatically. It can make up to eight additional Bedrock document calls each launch. Ordinary parent questions can make two further calls per question. A restart resets the document budget. No blanket backfill of 183 documents is performed.

The launchers look for the existing G-drive Python environment, then .venv, then Python on PATH. On another computer install backend/requirements.txt first. The two Ergo launchers use the model, region and credential settings from your environment or existing .env. Keep credentials private. The no-charge launcher clears the model settings.

## Try a family

Enter this in the family box.

> My daughter studies in Class 6 at Delhi Public School, RK Puram.

Click **Fill details**. Check the branch and grade. Click **Save & check notices**. If you already have children saved, use the children screen to add a profile. A missing nickname becomes Child 1 or the next available label. If you enter only DPS, choose the branch before saving.

Try **Show me the official sources**, **What are the latest circulars?**, **Are there exams tomorrow?**, or **What are the usual school timings?** after the scan. A question asked during a scan is a snapshot. The School notices panel refreshes automatically. Select another date to see earlier events that remain on the public site.

For a two-campus check, enter **Anu in Class 4 at DPS East of Kailash and Sam in Class 6 at DPS Mathura Road.** Check that each profile shows the correct campus link. The two profiles can belong to different schools even when both children are in the same class.

## Changes in 1.6.1

The main DPS RK Puram profile covers Classes 6 to 12. For Nursery through Class 5, choose DPS East of Kailash or DPS Vasant Vihar. Older profiles for these grades show two campus buttons on Home. Selecting one updates only that child's profile. The junior sites are checked separately. School-wide orders may also appear on the main school website. Verify coverage directly when planning attendance.

Both panels now report the current scan status. School notices shows file progress, the first collection issue when a scan is incomplete and whether automatic Ergo document review is enabled. Its session counter includes attempted document calls across selected schools, including failed attempts. It is not a billing report.

## Coverage and alerts

This pilot supports Maharaja Agrasen Model School in Pitampura, Delhi Public School RK Puram, its junior schools at East of Kailash and Vasant Vihar, Delhi Public School Mathura Road and Modern School Barakhamba Road. Branches are matched against a trusted directory. The Delhi education authority is monitored separately. The existing MAMS archive reader is retained.

The shared collector starts when a supported school is selected. It visits the public homepage and configured starting pages, follows relevant links up to three levels deep and checks up to 24 resources per new campus per cycle with a 42 MB scan threshold. It looks for notices, circulars, calendars, schedules and examinations. It reads accessible HTML, embedded PDF text and eligible scanned PDFs, PNG and JPEG images with Windows English OCR. Script-only pages, external document hosts, missing files and image-only details can leave gaps. The collector skips WhatsApp and sign-in routes. It never requests portal credentials.

The local reviewer checks explicit dates, weekdays when given, classes, exempt grades, exam exceptions and conflicting instructions. For supported seasonal tables, both column headings and time ranges are preserved. The app does not infer which season applies. Ambiguous exceptions, uncertain dates and OCR-only text are held back. Check the original linked documents before acting. A scan is never permission to travel.

On campuses using the shared collector the assistant quotes checked source passages. Optional Ergo document extraction can identify unfamiliar general notices. The app requires a matching original passage, date and grade scope before display. A model response cannot confirm attendance. The eight-call limit is shared across schools for each launch. Only eligible public text goes to automatic document extraction. Family setup stays local. The new campus answers use the checked passages directly.

Keep the launcher running for hourly checks. Keep the parent Home page open for browser alerts. The first scan establishes a baseline. New or changed checked notices for a saved grade from today onward appear in Updates. You can enable desktop alerts on supported browsers. No email or remote push is sent. Closing the launcher stops collection. The new monitoring service runs in the local preview only.

## Register another public campus

A developer can add a row in backend/kal_subah/schools.json using a unique school ID, official branch name, district, state, verified HTTPS homepage and unambiguous aliases. Optional seeds point to public starting pages. Omit the authority for an unregistered jurisdiction. Only Delhi entries can use delhi-doe. The collector also works from a homepage alone if the site has accessible, clearly labelled links. Restart the launcher and test matching, school identity, class filtering, dates and links before offering it to families. The directory requires a separate trusted domain per campus. Sites sharing a domain, loading everything with JavaScript or using external file hosts need additional validation or integration.

## Existing MAMS checks

If prompted, enter “Aru is in Class 4 and Ani is in Class 9. Both go to MAMS.” Click Fill details, then Save & check notices. Leave the window running. The expanded MAMS panel shows scan progress, automatic review totals and conflicts. Wait until both sources finish. New scans start one hour after each cycle finishes. Existing chat turns are snapshots.

## Verify the class answers

Try the following questions individually. These examples depend on the relevant PDFs remaining available and passing checks.

- Did both children have hybrid classes on 2026-11-17? Look for Circular 51 for Aru and a separate answer for Ani. A later school resumption can bound an earlier hybrid notice.
- Did both children have physical classes on 2026-11-19? Check Circular 52, which announces a return to physical classes. This describes the notice rather than proving either child actually attended.
- Was there a PTM on 2026-11-21? Circular 54 disagrees about which grades are included. The app should flag this for review. A second PDF with the same reference may be missing.
- Do both children have school tomorrow? Incomplete coverage or a missing timetable must leave attendance unconfirmed.

## MAMS review rules

The MAMS reviewer checks public embedded text against the registered school, exact original URL, listing number, issue date, academic year, wording, dates, grade range and activity. It separates exams from regular lessons. It checks the active school archive on each scan. A duplicate or ambiguous reference can produce a warning but cannot authorize attendance. Replaced PDFs drop out of the class view.

The parent view can show a sourced statement without giving permission to travel. Published totals count documents supplying checked statements. Only supported single-day rules are also written to the local notice registry. Examples include leave, holidays, explicitly scoped class modes, exact start times and exam exceptions in supported formats. Hybrid changes, attached resumption orders and meetings are reported as statements only. The app does not convert a resumption date into a permanent timetable. An open-ended hybrid order without a checked successor is shown only on its start date. Authority holiday lookup is limited to historical orders with matching dates and school scope in the attached notification. School and authority coverage checks still control attendance.

The optional Ergo reviewer extracts structured events from eligible recent public MAMS PDFs. It requires exact source quotes and agreement with the local checks on class, date, time and activity. AI disagreement, uncertain wording, unreadable attachments and exhausted checks go to review. Only public notice text goes into document extraction. The model cannot publish on its own. The local Documents view displays hold reasons and available draft suggestions. A previously reviewed or conflicting interpretation needs a reviewer.

The separate school-wide index shows up to eight matching PDF headers from the last 30 days. These can concern other grades. HTTP 404 means the school did not provide the listed file. Missing files remain gaps and are retried. Windows English OCR works locally on eligible scans. Its text stays pending until checked. Model recognition and OCR can both make mistakes.

## Limits and tests

This is an isolated local pilot. Collection, approvals, AI cache and review records use a temporary database and are discarded on exit. The original database is unchanged. This build does not deploy AWS resources, send email, operate while closed or provide a verified weekly timetable. It does not automatically approve all forms of circular. Unsupported documents, conflicts, stale sources and missing files can still prevent a confirmed answer.

## Verification

The regression suite covers separate campuses, class exceptions, changed files, invalid dates, conflicting sources, seasonal tables, untrusted links and simulated model output. Browser testing used a 390-pixel viewport and simulated school downloads. Windows OCR was checked on generated test images. Live downloads could not be verified in the development environment because it could not resolve the school domains. Live Bedrock extraction was not run. Check source availability in the pilot before relying on a school.
