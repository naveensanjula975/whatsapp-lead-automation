"""Give or remove platform administrator access.

    python -m scripts.grant_admin person@example.com
    python -m scripts.grant_admin person@example.com --remove

Uses the Firebase project in FIREBASE_PROJECT_ID with your own Google credentials. The person
must sign in again before the change takes effect.
"""

import argparse

import firebase_admin
from firebase_admin import auth

from app.config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("email")
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()

    project = get_settings().firebase_project_id
    firebase_admin.initialize_app(options={"projectId": project})
    user = auth.get_user_by_email(args.email)
    change = "Remove administrator access from" if args.remove else "Give administrator access to"
    if input(f"{change} {args.email} in {project}? Type yes: ").strip() != "yes":
        raise SystemExit("Nothing was changed")
    claims = {k: v for k, v in (user.custom_claims or {}).items() if k != "super_admin"}
    if not args.remove:
        claims["super_admin"] = True
    auth.set_custom_user_claims(user.uid, claims)
    # Ends existing sessions, so removed access cannot linger in an old token.
    auth.revoke_refresh_tokens(user.uid)
    print("Done. They must sign in again.")


if __name__ == "__main__":
    main()
