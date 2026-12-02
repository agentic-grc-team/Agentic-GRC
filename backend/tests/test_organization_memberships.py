"""AGRC-243: organization membership management (list, invite in-app, change, suspend, remove)."""

import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.endpoints import organizations as org
from app.core.config import Settings
from app.db.models import (
    IndustrySector,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationSize,
    User,
)
from app.db.session import get_engine
from app.schemas.organizations import InvitationCreate, MembershipUpdate, OrganizationCreate


class OrganizationMembershipManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.engine = get_engine()
            with cls.engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
        except (OSError, SQLAlchemyError, RuntimeError) as exc:
            raise unittest.SkipTest("PostgreSQL is unavailable for integration tests.") from exc

    def setUp(self) -> None:
        self.connection = self.engine.connect()
        self.transaction = self.connection.begin()
        self.session = Session(bind=self.connection, join_transaction_mode="create_savepoint")
        if self.session.get(IndustrySector, "other") is None:
            self.session.add(IndustrySector(code="other", label="Other / not specified"))
        if self.session.get(OrganizationSize, "unknown") is None:
            self.session.add(OrganizationSize(code="unknown", label="Not specified"))
        self.platform_admin = self._user("platform-admin", is_platform_admin=True)
        self.session.commit()

        created = org.create_organization(
            OrganizationCreate(name=f"Client {uuid4()}", sector_code="other", size_code="unknown"),
            self.session,
            self.platform_admin,
        )
        self.organization_id = created.id
        self.org_admin = self._user("org-admin")
        self.consultant = self._user("consultant")
        self.representative = self._user("representative")
        self.outsider = self._user("outsider")
        self.org_admin_membership = self._member(self.org_admin, "administrator")
        self.consultant_membership = self._member(self.consultant, "consultant")
        self.representative_membership = self._member(self.representative, "representative")
        # The creating platform admin is not part of the scenarios below.
        self._platform_admin_membership().status = "suspended"
        self.session.commit()

    def tearDown(self) -> None:
        self.session.close()
        self.transaction.rollback()
        self.connection.close()

    def _user(self, label: str, *, is_platform_admin: bool = False) -> User:
        user_id = uuid4()
        email = f"{label}-{uuid4()}@example.com"
        now = datetime.now(timezone.utc)
        self.connection.execute(
            text(
                "INSERT INTO auth.users "
                "(id, aud, role, email, encrypted_password, email_confirmed_at, "
                "raw_app_meta_data, raw_user_meta_data, created_at, updated_at) "
                "VALUES (:id, 'authenticated', 'authenticated', :email, '', :now, "
                "'{}'::jsonb, '{}'::jsonb, :now, :now)"
            ),
            {"id": user_id, "email": email, "now": now},
        )
        user = User(id=user_id, email=email, is_platform_admin=is_platform_admin)
        self.session.add(user)
        self.session.flush()
        return user

    def _member(self, user: User, role: str) -> OrganizationMembership:
        membership = OrganizationMembership(
            organization_id=self.organization_id, user_id=user.id, role=role, status="active"
        )
        self.session.add(membership)
        self.session.flush()
        return membership

    def _platform_admin_membership(self) -> OrganizationMembership:
        return self.session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == self.organization_id,
                OrganizationMembership.user_id == self.platform_admin.id,
            )
        )

    def _status_code(self, call) -> int:
        with self.assertRaises(HTTPException) as raised:
            call()
        return raised.exception.status_code

    # Listing

    def test_administrator_lists_members_with_email_role_and_status(self) -> None:
        members = org.list_members(self.organization_id, self.session, self.org_admin)
        by_user = {member.user_id: member for member in members}
        self.assertEqual(by_user[self.consultant.id].email, self.consultant.email)
        self.assertEqual(by_user[self.representative.id].role, "representative")
        self.assertEqual(by_user[self.platform_admin.id].status, "suspended")

    def test_non_administrators_cannot_list_or_manage_members(self) -> None:
        for actor in (self.consultant, self.representative, self.outsider):
            with self.subTest(actor=actor.email):
                self.assertEqual(
                    self._status_code(lambda: org.list_members(self.organization_id, self.session, actor)),
                    403,
                )
                self.assertEqual(
                    self._status_code(
                        lambda: self._invite_in_app(self.outsider.email, actor=actor)
                    ),
                    403,
                )
                self.assertEqual(
                    self._status_code(
                        lambda: org.update_member(
                            self.organization_id,
                            self.representative_membership.id,
                            MembershipUpdate(role="administrator"),
                            self.session,
                            actor,
                        )
                    ),
                    403,
                )
                self.assertEqual(
                    self._status_code(
                        lambda: org.remove_member(
                            self.organization_id, self.consultant_membership.id, self.session, actor
                        )
                    ),
                    403,
                )

    def test_administrator_of_another_organization_cannot_manage_members(self) -> None:
        other = org.create_organization(
            OrganizationCreate(name=f"Other {uuid4()}", sector_code="other", size_code="unknown"),
            self.session,
            self.platform_admin,
        )
        other_admin = self._user("other-admin")
        self.session.add(
            OrganizationMembership(
                organization_id=other.id, user_id=other_admin.id, role="administrator", status="active"
            )
        )
        self.session.commit()
        self.assertEqual(
            self._status_code(lambda: org.list_members(self.organization_id, self.session, other_admin)),
            403,
        )
        # A membership id from this organization cannot be reached through the other one.
        self.assertEqual(
            self._status_code(
                lambda: org.remove_member(other.id, self.consultant_membership.id, self.session, other_admin)
            ),
            404,
        )

    def test_unknown_organization_returns_not_found(self) -> None:
        self.assertEqual(
            self._status_code(lambda: org.list_members(uuid4(), self.session, self.platform_admin)),
            404,
        )

    # In-app invitations (no email, no consent bypass)

    def _invite_in_app(self, email: str, *, actor: User | None = None, role: str = "consultant"):
        with patch.object(org, "send_invitation_email") as send_email:
            created = org.create_invitation(
                self.organization_id,
                InvitationCreate(email=email, role=role, delivery="in_app"),
                self.session,
                actor or self.org_admin,
                Settings(),
            )
        send_email.assert_not_called()
        return created

    def test_in_app_invitation_needs_acceptance_before_access(self) -> None:
        invitation = self._invite_in_app(f"  {self.outsider.email.upper()} ", role="representative")
        self.assertEqual((invitation.status, invitation.delivery_status), ("pending", "not_sent"))
        # No membership until the invited user accepts.
        self.assertIsNone(
            self.session.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == self.organization_id,
                    OrganizationMembership.user_id == self.outsider.id,
                )
            )
        )
        stored = self.session.get(OrganizationInvitation, invitation.id)
        self.assertIsNone(stored.token_hash)

        pending = org.list_my_invitations(self.session, self.outsider)
        self.assertIn(invitation.id, {item.id for item in pending})
        accepted = org.accept_invitation(invitation.id, self.session, self.outsider)
        self.assertEqual(accepted.role, "representative")
        self.assertIsNotNone(org._active_membership(self.session, self.organization_id, self.outsider.id))

    def test_in_app_invitation_response_does_not_reveal_whether_an_account_exists(self) -> None:
        existing = self._invite_in_app(self.outsider.email)
        unknown = self._invite_in_app(f"nobody-{uuid4()}@example.com")
        ignored = {"id", "email", "expires_at"}
        self.assertEqual(existing.model_dump(exclude=ignored), unknown.model_dump(exclude=ignored))

    def test_in_app_invitation_cannot_grant_administrator(self) -> None:
        with self.assertRaises(ValidationError):
            InvitationCreate(email=self.outsider.email, role="administrator", delivery="in_app")

    def test_in_app_invitation_for_a_current_member_or_pending_invite_conflicts(self) -> None:
        self.assertEqual(self._status_code(lambda: self._invite_in_app(self.consultant.email)), 409)
        self._invite_in_app(self.outsider.email)
        self.assertEqual(self._status_code(lambda: self._invite_in_app(self.outsider.email)), 409)

    def test_invalid_role_or_status_is_rejected_by_the_schema(self) -> None:
        with self.assertRaises(ValidationError):
            MembershipUpdate(role="owner")
        with self.assertRaises(ValidationError):
            MembershipUpdate(status="deleted")
        self.assertEqual(
            self._status_code(
                lambda: org.update_member(
                    self.organization_id,
                    self.consultant_membership.id,
                    MembershipUpdate(),
                    self.session,
                    self.org_admin,
                )
            ),
            422,
        )

    # Changing and removing

    def test_role_change_is_used_by_the_next_authorization_decision(self) -> None:
        self.assertEqual(
            self._status_code(lambda: org.list_members(self.organization_id, self.session, self.consultant)),
            403,
        )
        org.update_member(
            self.organization_id,
            self.consultant_membership.id,
            MembershipUpdate(role="administrator"),
            self.session,
            self.org_admin,
        )
        self.assertTrue(org.list_members(self.organization_id, self.session, self.consultant))

    def test_suspended_or_removed_member_loses_access(self) -> None:
        org.get_organization(self.organization_id, self.session, self.representative)
        updated = org.update_member(
            self.organization_id,
            self.representative_membership.id,
            MembershipUpdate(status="suspended"),
            self.session,
            self.org_admin,
        )
        self.assertEqual(updated.status, "suspended")
        self.assertIsNone(org._active_membership(self.session, self.organization_id, self.representative.id))
        self.assertEqual(
            self._status_code(
                lambda: org.get_organization(self.organization_id, self.session, self.representative)
            ),
            404,
        )

        org.update_member(
            self.organization_id,
            self.representative_membership.id,
            MembershipUpdate(status="active"),
            self.session,
            self.org_admin,
        )
        org.get_organization(self.organization_id, self.session, self.representative)

        org.remove_member(self.organization_id, self.consultant_membership.id, self.session, self.org_admin)
        self.assertIsNone(org._active_membership(self.session, self.organization_id, self.consultant.id))
        self.assertEqual(
            self._status_code(lambda: org.get_organization(self.organization_id, self.session, self.consultant)),
            404,
        )
        self.assertEqual(
            self._status_code(
                lambda: org.remove_member(
                    self.organization_id, self.consultant_membership.id, self.session, self.org_admin
                )
            ),
            404,
        )

    def test_administrator_cannot_change_or_remove_own_membership(self) -> None:
        self._member(self._user("second-admin"), "administrator")
        self.session.commit()
        self.assertEqual(
            self._status_code(
                lambda: org.update_member(
                    self.organization_id,
                    self.org_admin_membership.id,
                    MembershipUpdate(role="consultant"),
                    self.session,
                    self.org_admin,
                )
            ),
            403,
        )
        self.assertEqual(
            self._status_code(
                lambda: org.remove_member(
                    self.organization_id, self.org_admin_membership.id, self.session, self.org_admin
                )
            ),
            403,
        )
        self.session.refresh(self.org_admin_membership)
        self.assertEqual(self.org_admin_membership.role, "administrator")

    def test_last_active_administrator_cannot_be_demoted_suspended_or_removed(self) -> None:
        for change in (MembershipUpdate(role="consultant"), MembershipUpdate(status="suspended")):
            with self.subTest(change=change):
                self.assertEqual(
                    self._status_code(
                        lambda: org.update_member(
                            self.organization_id,
                            self.org_admin_membership.id,
                            change,
                            self.session,
                            self.platform_admin,
                        )
                    ),
                    409,
                )
        self.assertEqual(
            self._status_code(
                lambda: org.remove_member(
                    self.organization_id, self.org_admin_membership.id, self.session, self.platform_admin
                )
            ),
            409,
        )

        # With a second active administrator the change is allowed.
        self._member(self._user("second-admin"), "administrator")
        self.session.commit()
        demoted = org.update_member(
            self.organization_id,
            self.org_admin_membership.id,
            MembershipUpdate(role="consultant"),
            self.session,
            self.platform_admin,
        )
        self.assertEqual(demoted.role, "consultant")


if __name__ == "__main__":
    unittest.main()
