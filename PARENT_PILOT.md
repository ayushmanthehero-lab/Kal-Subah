# Kal Subah 1.6.1 | Start here

For the multi-school preview run **Start_Checked_Parents.bat**. Read [PARENT_ASSISTANT.md](PARENT_ASSISTANT.md) for the school list, test prompts, limits and optional paid Ergo launcher. The instructions below describe older builds and other deployment modes.

---

# Parent pilot • 19 December 2026

Extract to a new folder. For a no-charge parent check on the existing Windows machine, double-click Preview_Parents.bat. It uses port 8766, a temporary database copy, no .env, no scheduled checks and no Bedrock. It looks for the current folder's database, then the G-drive parent installation. On a new machine install the dependencies in section 1 first. Keep the preview on this computer. Local access includes reviewer privileges.

Try "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS." Choose Fill details and Save & check notices. Reopen Home and check the two saved aliases. Switch to exams. If coverage is incomplete, open the source links and confirm with the school. Unknown never means school is open or closed.

## Before inviting families

1. Stop the previous launcher before using Start_G_Drive.bat. It prefers the parent database when making a first copy, reuses existing settings and can resume paid work. Do not run two monitors. Review AUTO_DRAFT_NOTICES and pending jobs first.
2. Resolve the MAMS failed fetch. Run python scripts/check_live_sources.py --source mams-circulars --json for discovery and then run the full source check in Sources. Inspect missing file URLs. Keep coverage incomplete until the entire monitored listing and recent PDFs pass. Delhi and MAMS require independent initial coverage review. Register an official term timetable including teaching weekdays and dated exceptions. Only MAMS is currently registered as a real school.
3. Follow START_HERE.md sections 4 through 8 for a separate Mumbai staging stack and Vercel static frontend. The cloud database starts separately. Register and verify sources there. EnableSchedules=true and an enabled monitor on each source are needed. Check the last successful scan advances on its own. Do not expose the local server or upload .data, .env or credentials.
4. Sign in as a parent, open Updates, follow a class and enable the evening summary. Choose email separately with a verified account. Check one delivery after 6 pm IST, no repeat on the next poll, and a separate change alert after a correction in a test school. Confirm SES delivery and opt-out. Guest updates require the site to be open. Add the HTTPS site to the home screen from the browser. Network access is required.
5. Keep the pilot private until collection, verified instructions, persistence after restart and real email delivery pass. Disable schedules and pause monitors to stop periodic jobs.

## Automatic decisions

Reviewed timetables apply to matching days automatically. The optional AUTO_MAMS_LEAVE=true environment setting or AutoMamsLeave=true SAM parameter permits only newly listed single-page MAMS study leave notices for Classes 10 and 12 matching the entire supported template. This is off by default. Inspect the template in backend/kal_subah/automatic.py before enabling. The rule requires an established school baseline and rejects overlapping dated orders and multiple pending school documents. The resolver still checks authority coverage and conflicts. Exams stay separate. No general closure, remote learning or timing draft is approved by AI. Repeated identical extracted text from the same source skips automatic redrafting but each original remains available for review.

## Local evidence

308 pytest tests and 182 subtests passed. One dependency deprecation warning. Chrome passed 14 browser checks including 9 replay scenarios, plus a separate public access check. A 390 px preview with a copy of the existing database returned unknown for Classes 4 and 9 with both source links. Static export tested with a placeholder origin. No cloud deployment, paid inference, real SES delivery or fully successful school crawl was verified.
