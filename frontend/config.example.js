/* Copy to config.js after deployment. These are public SPA settings, not secrets.
 * Cognito callback and sign-out URLs must both be your website origin + '/'.
 * Empty API_BASE uses the same origin for the local server.
 */
window.KAL_SUBAH_CONFIG = Object.freeze({
  API_BASE: "https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com",
  AUTH_MODE: "cognito",
  COGNITO_DOMAIN: "https://YOUR_DOMAIN.auth.ap-south-1.amazoncognito.com",
  CLIENT_ID: "YOUR_PUBLIC_APP_CLIENT_ID",
  REGION: "ap-south-1"
});
