#!/usr/bin/env python3
"""Set Cognito callback URLs to the deployed HTTPS site and write public config."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from aws_common import ROOT, arguments, required, session_and_outputs


def main() -> None:
    args = arguments(__doc__)
    session, out = session_and_outputs(args)
    required(out, "ApiUrl", "WebsiteUrl", "CognitoUserPoolId", "CognitoUserPoolClientId", "CognitoHostedUiUrl")
    website = out["WebsiteUrl"].rstrip("/")
    api = out["ApiUrl"].rstrip("/")
    if urlsplit(website).scheme != "https" or urlsplit(api).scheme != "https":
        raise SystemExit("Deployment outputs must use HTTPS")
    client = session.client("cognito-idp")
    current = client.describe_user_pool_client(UserPoolId=out["CognitoUserPoolId"],
                                               ClientId=out["CognitoUserPoolClientId"])["UserPoolClient"]
    # UpdateUserPoolClient resets omitted options to defaults. Preserve every
    # supported existing input, while removing Describe-only metadata.
    accepted = set(client.meta.service_model.operation_model("UpdateUserPoolClient").input_shape.members)
    update = {key: value for key, value in current.items() if key in accepted}
    update.update(UserPoolId=out["CognitoUserPoolId"], ClientId=out["CognitoUserPoolClientId"],
                  CallbackURLs=[website + "/"], LogoutURLs=[website + "/"], DefaultRedirectURI=website + "/",
                  AllowedOAuthFlows=["code"], AllowedOAuthFlowsUserPoolClient=True,
                  AllowedOAuthScopes=["openid", "email", "profile", "aws.cognito.signin.user.admin"])
    update.setdefault("SupportedIdentityProviders", ["COGNITO"])
    client.update_user_pool_client(**update)
    domain = out["CognitoHostedUiUrl"].rstrip("/")
    if not domain.startswith("https://"):
        domain = "https://" + domain
    config = {"API_BASE": api, "AUTH_MODE": "cognito", "COGNITO_DOMAIN": domain,
              "CLIENT_ID": out["CognitoUserPoolClientId"], "REGION": out.get("CognitoRegion", args.region)}
    path = ROOT / "frontend" / "config.js"
    temporary = path.with_suffix(".js.tmp")
    temporary.write_text("// Public deployment settings. Contains no credentials.\nwindow.KAL_SUBAH_CONFIG = "
                         + json.dumps(config, indent=2, ensure_ascii=True) + ";\n", encoding="utf-8")
    temporary.replace(path)
    print("Cognito callback and logout URL:", website + "/")
    print("Wrote public frontend/config.js. Next run scripts/aws_publish.py with the same stack and region.")
    print("Repeat configuration and publishing after a SAM update resets the bootstrap callbacks.")


if __name__ == "__main__":
    main()
