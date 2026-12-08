"""Provision the first administrator after sign-in on a hosted instance."""
import argparse

from sqlalchemy import select

from .config import Settings
from .db import database
from .models import Membership, Organization, Profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("organization")
    parser.add_argument("email")
    parser.add_argument("--sensitive", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_env()
    _, sessions = database(settings.database)
    with sessions.begin() as db:
        organization = db.get(Organization, args.organization)
        profile = db.scalar(select(Profile).where(Profile.email == args.email.lower(), Profile.active.is_(True)))
        if not organization or not profile:
            parser.error("Import the organization and have the user sign in before provisioning.")
        membership = db.scalar(select(Membership).where(Membership.profile == profile.id, Membership.org == organization.id))
        if not membership:
            membership = Membership(profile=profile.id, org=organization.id)
            db.add(membership)
        membership.role, membership.active, membership.sensitive = "admin", True, args.sensitive
        membership.department, membership.division = None, None
    print("Administrator membership saved.")


if __name__ == "__main__":
    main()
