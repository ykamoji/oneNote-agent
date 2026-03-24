import os


class AuthenticationError(Exception):
    pass


def get_access_token() -> str:
    token = os.getenv("ONENOTE_ACCESS_TOKEN", "").strip()
    if not token:
        raise AuthenticationError(
            "ONENOTE_ACCESS_TOKEN is not set in .env.\n"
            "Get a token from https://developer.microsoft.com/graph/graph-explorer\n"
            "Sign in, grant Notes.Read / Notes.Read.All, then copy the token from the 'Access token' tab."
        )
    return token
