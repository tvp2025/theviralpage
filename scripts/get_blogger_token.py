"""One-time helper to obtain a Google OAuth2 refresh token for Blogger Data API v3."""

import os
from urllib.parse import urlencode

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/blogger"
REDIRECT_URI = "http://localhost"


def main() -> None:
    client_id = os.getenv("BLOGGER_CLIENT_ID") or input("Enter Google OAuth Client ID: ").strip()
    client_secret = os.getenv("BLOGGER_CLIENT_SECRET") or input("Enter Google OAuth Client Secret: ").strip()

    params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    }
    print("\n1. Open this URL in your browser and authorize Blogger access:")
    print(f"{AUTH_URL}?{urlencode(params)}\n")
    print("2. After approving, the browser redirects to http://localhost/?code=... (page won't load, that's expected).")
    code = input("3. Paste the 'code' query parameter from the URL bar: ").strip()

    resp = requests.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    resp.raise_for_status()
    tokens = resp.json()
    print("\nSuccess! Save this as your GitHub Secret BLOGGER_REFRESH_TOKEN:")
    print(tokens.get("refresh_token", ""))


if __name__ == "__main__":
    main()
