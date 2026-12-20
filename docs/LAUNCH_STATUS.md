> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Kal Subah 1.1 — launch status and first steps

The updated project runs locally and includes an AWS deployment path. The existing visual theme is preserved, with simpler parent and reviewer flows. It is a **launch candidate for a small independent public-source pilot**. It has not been deployed to your AWS account, and current school attendance has not been verified from this build environment.

## You can begin without a school contact

Start as the operator of an independent information service. The app follows a small registered set of public pages: initially the Delhi Directorate of Education public circular index and Maharaja Agrasen Model School's circular archive. These are public-source integrations, not school partnerships or endorsements.

You operate the review queue. A new document is collected as evidence, then someone checks its meaning, dates and class scope before the app uses it. This is the work the pilot needs even if the collection runs automatically. If a school later participates, the optional School desk lets a verified account submit or publish documents for that school only.

Private WhatsApp notices and school-management portals do not become accessible because their school is listed in this app. If a reliable ordinary timetable or a relevant private instruction cannot be established, the parent answer must remain unconfirmed. A public-source pilot should invite families only after actual coverage and answers have been checked.

## What is easier in the interface

| Person | Main flow |
| --- | --- |
| Parent | Add an alias, select school and class, then read **Tomorrow**. Today is one click away. |
| Parent checking an exception | Open **Another date or an exam?** only when needed. |
| App reviewer | Check the source, open a new original, complete labelled fields, preview, then publish the checked interpretation. |
| Optional authorized school staff | Open **School staff desk** from the account menu; submit an original or review within the granted school. |

Technical JSON, fingerprints and registry editing sit behind advanced disclosures. They are not required for reviewing an ordinary notice. Colours, fonts, illustrations and the existing overall theme remain in place.

## What was added to make real operation possible

**Public collection.** The MAMS connector walks its advertised circular pages and checks pagination consistency. The Delhi connector reads visible dated public-index entries and supported document wrappers. Each source retains its checked pages, collection window and failures. A recent discovery window does not erase an older approved notice.

**Normal school days.** A reviewer can enter a school timetable from reliable evidence, including term dates and explicit teaching weekdays. A dated closure or timing instruction can change the applicable fields temporarily. The ordinary timetable resumes after that exception expires. The app does not invent a term calendar or use an online-class time as a physical reporting time.

**A workable review process.** The guided form asks for the original's reference, dates, classes, instructions and exact supporting passages. Preview checks the interpretation without publishing it. Editing invalidates the preview. Publication records the decision and audit together; conflicting or incomplete material remains unresolved.

**Optional school submissions.** Bounded PDF/text uploads preserve their original bytes and carry a clear submitted-document label. Staff permissions are school-specific and revocable. They do not allow a school account to publish an authority notice, and an upload does not make a website's coverage current.

**Deployment and operations.** The AWS helper checks the environment, builds, deploys, configures login, publishes the frontend and checks public endpoints. Scheduled collection remains off initially. The review desk can enable or pause individual sources after the AWS schedule is enabled.

## Try it on your Windows computer

1. Install Python 3.12 from [python.org](https://www.python.org/downloads/).
2. Extract `Kal_Subah_Launch_Pilot.zip`.
3. Open the `kal-subah` folder and double-click **Start_Kal_Subah.bat**.
4. The launcher installs the pinned Python dependencies, starts the local server and opens your browser. Stop it with Ctrl+C in its window.

The normal live screen initially shows unverified coverage. That is expected. **Historical replay** demonstrates the researched examples without turning them into current school advice. The local app needs neither AWS credentials nor a paid model API.

## Deploy to AWS

Follow [LAUNCH_ON_AWS.md](LAUNCH_ON_AWS.md). Use AWS CloudShell in Mumbai (`ap-south-1`), upload the ZIP and extract it. The guide includes tool checks, the Python environment, the launch command and recovery steps. It avoids requiring WSL or Docker on your Windows computer.

The deployment helper is read-only by default. Its explicit `--deploy` mode creates billable AWS resources. It has not been run successfully in your account as part of this release.

After deployment, sign up through the app and add your own user to the Cognito **reviewers** group. This is an app operator role, not a claim of school employment. Then establish real source coverage through the review desk before enabling collection schedules or inviting families.

## First operator session

1. **Check both configured public sources.** Examine the actual originals, checked pages, dates and connector boundaries. A failed job is not a successful freshness check.
2. **Establish the school's current baseline.** Review its term timetable, current calendar and any still-applicable older instructions. Collect an older document explicitly if the recent window does not include it.
3. **Review relevant circulars.** Choose the classes and activities covered; enter exact passages; preview; publish. Reject unrelated material with a reason. Leave ambiguous material pending.
4. **Acknowledge the bounded coverage.** This records what was actually checked. It does not approve documents or promise access to private announcements.
5. **Check parent outcomes.** Compare at least two classes, a normal teaching day, a holiday, and any exam exception against the originals. An absent reporting time must remain absent.
6. **Enable the AWS schedule, reload the app, then enable automatic checks for each reviewed source.** Keep the queue staffed. Fresh collection cannot substitute for reviewing a new instruction.

Use a separate synthetic school for invented test scenarios. Historical or invented closures must not be published as current instructions under the real school's name.

## Verification and remaining work

The current run passed **257 backend tests**, with **182 passing subtest outcomes** reported separately. The actual frontend/API workflow passed **9 DOM checks across 32 HTTP requests**, with no runtime or HTTP errors. All 14 JavaScript files parsed, and the AWS template passed CloudFormation linting.

The remaining verification is concrete: current browser layout, actual school-source fetches from the deployed environment, cloud login/permissions, and the enabled AWS services. Here, browser execution was blocked by a missing Chromium binary, school-source DNS resolution failed, and AWS CLI/SAM/account access were unavailable. The full evidence and reproducible commands are in [VALIDATION.md](VALIDATION.md).

The deployment package is ready to take into your account. The public service is not yet running, a school has not endorsed it, and parent demand has not yet been tested. The next launch step is the CloudShell deployment followed by one carefully reviewed school baseline.
