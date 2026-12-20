# Kal Subah · Mumbai and Ergo verification

Reviewed on 18 December 2026. The attached Library object was 1,631,853 bytes. Its download host was unreachable from the test shell. The local Downloads copy and original reviewed release both matched SHA-256 46e3d35d40c804e0a2b92db8cd673740f86ce4f6593233baf3f7dea36fe771e4 and this size. The fixes start from that local release. The attachment itself was not independently hashed.

## Results

- Fresh Windows Python 3.13 virtual environment, all pinned backend packages installed from the local wheel cache. pip check passed. Test tools are pinned to the versions used.
- 275 pytest tests and 182 subtests passed. Two nonfatal deprecations cover Starlette's httpx test transport and Mangum's event-loop initialization. These should be revisited during dependency upgrades.
- 12 browser checks plus 6 launch checks passed in Chrome. Includes nine replays, 390-pixel layout, synthetic staff uploads, user approval, stale sources, correction, mobile and offline behavior. Two expected console errors during negative checks. No uncaught JavaScript errors. Reports and screenshots are in verification/shots and verification/launchshots.
- All frontend JavaScript files passed node --check. Generated Vercel folder was loaded in Chrome with a simulated cross-origin API backed by FastAPI and SQLite. The Ergo reply was mocked. A replay returned remote and physical decisions, and the API rejected a mismatched origin.
- cfn-lint 1.59.0 passed for ap-south-1. All 13 PowerShell blocks parsed. The HTML setup guide fit 390 and 1366 pixel widths and rendered 14 copy controls including the environment block.

## Changes

- Mumbai configuration, IAM for global Ergo in the deployment region, permanent Vercel origin in the API, Lambda and Cognito. Reduced synchronous cloud inference timeout and disabled retries in this path to leave time for the local fallback. Disabled optional detailed route metrics.
- Cloud checker now handles the limited public health response, tests CORS preflight when requested and verifies an actual validated AI response. DynamoDB configuration is checked separately in the setup guide.
- Local initialization serialized to prevent duplicate stores during simultaneous startup requests. Windows launcher supports Python 3.13 or 3.12 and the environment reader handles UTF-8 BOM.
- Correct start time and previous notification details. Clearer handling of multiple classes, duplicate school keywords, conflicting child information and invalid explicit dates. Overlapping assistant requests no longer reset each other's state.
- Refreshed browser test assertions, disabled accidental AI credentials during isolated UI checks, and limited static build contents to web assets. Added issue-specific regression tests.

## Boundaries

No live resources were provisioned. No AWS charges, SES receipt, real Ergo responses, Cognito login, live notice coverage, Vercel release, Docker Lambda build, AWS account permissions or parent study results were verified. The actual cloud steps need a connected machine with authorized accounts. No guarantee of bug-free behavior. Input parsing remains rule-based, so use explicit schools, grades and calendar dates. The Hindi toggle covers selected content. Global Ergo can route outside India. A public API can incur costs, and the application rate limits apply per running instance. Earlier validation documents refer to older builds.
