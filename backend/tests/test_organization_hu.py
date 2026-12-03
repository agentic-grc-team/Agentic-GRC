import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.endpoints import auth as auth_endpoint
from app.api.v1.endpoints import organizations as organization_endpoints
from app.api.v1.endpoints import reference_data
from app.core.config import Settings
from app.db.models import IndustrySector, OrganizationMembership, OrganizationSize, User
from app.db.session import get_engine
from app.schemas.organizations import InvitationAccept, InvitationCreate, OrganizationCreate
from app.security.invitations import hash_invitation_token
from app.security.supabase import SupabaseIdentity


class OrganizationInvitationFlowTests(unittest.TestCase):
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
        admin_id = uuid4()
        admin_email = f"admin-{uuid4()}@example.com"
        self._insert_auth_user(admin_id, admin_email)
        self.admin = User(
            id=admin_id,
            email=admin_email,
            is_platform_admin=True,
        )
        self.session.add(self.admin)
        if self.session.get(IndustrySector, "other") is None:
            self.session.add(IndustrySector(code="other", label="Other / not specified"))
        if self.session.get(OrganizationSize, "unknown") is None:
            self.session.add(OrganizationSize(code="unknown", label="Not specified"))
        self.session.flush()
        self.session.commit()

    def tearDown(self) -> None:
        self.session.close()
        self.transaction.rollback()
        self.connection.close()

    def _insert_auth_user(self, user_id, email: str) -> None:
        now = datetime.now(timezone.utc)
        self.connection.execute(
            text(
                "INSERT INTO auth.users "
                "(id, aud, role, email, encrypted_password, email_confirmed_at, "
                "raw_app_meta_data, raw_user_meta_data, created_at, updated_at) "
                "VALUES (:id, 'authenticated', 'authenticated', :email, '', :confirmed_at, "
                "'{}'::jsonb, '{}'::jsonb, :created_at, :updated_at)"
            ),
            {
                "id": user_id,
                "email": email,
                "confirmed_at": now,
                "created_at": now,
                "updated_at": now,
            },
        )

    def _create_organization(self, name: str):
        return organization_endpoints.create_organization(
            OrganizationCreate(name=name, sector_code="other", size_code="unknown"),
            self.session,
            self.admin,
        )

    def test_baseline_catalogs_are_listed_and_can_be_used_to_create_organizations(self) -> None:
        sectors = reference_data.list_industry_sectors(self.session, self.admin)
        sizes = reference_data.list_organization_sizes(self.session, self.admin)
        sector_by_label = {item.label.strip().lower(): item for item in sectors}
        size_by_label = {item.label.strip().lower(): item for item in sizes}
        sector = sector_by_label["healthcare"]
        size = size_by_label["small (10–49 employees)"]
        self.assertEqual(sectors[-1].code, "other")
        self.assertEqual(sizes[-1].code, "unknown")
        bands = [
            "micro (1–9 employees)",
            "small (10–49 employees)",
            "medium (50–249 employees)",
            "large (250–999 employees)",
            "enterprise (1,000+ employees)",
        ]
        self.assertEqual(
            [item.label.strip().lower() for item in sizes if item.label.strip().lower() in bands],
            bands,
        )
        created = organization_endpoints.create_organization(
            OrganizationCreate(name=f"Catalog QA {uuid4()}", sector_code=sector.code, size_code=size.code),
            self.session,
            self.admin,
        )
        self.assertEqual(created.sector_code, sector.code)
        self.assertEqual(created.sector, sector.label)
        self.assertEqual(created.size_code, size.code)
        self.assertEqual(created.size, size.label)

    def test_size_order_survives_a_translated_label(self) -> None:
        self.session.execute(
            text("UPDATE public.organization_sizes SET label = 'Pequeña' WHERE code = 'small'")
        )
        self.session.flush()
        sizes = reference_data.list_organization_sizes(self.session, self.admin)
        codes = [size.code for size in sizes]
        assert codes.index("micro") < codes.index("small") < codes.index("medium")
        assert codes[-1] == "unknown"

    def test_duplicate_organization_name_requires_explicit_confirmation(self) -> None:
        name = f"Client {uuid4()}"
        self._create_organization(name)

        with self.assertRaises(HTTPException) as duplicate:
            self._create_organization(name)
        self.assertEqual(duplicate.exception.status_code, 409)
        duplicate_id = duplicate.exception.detail["matches"][0]["id"]

        confirmed = organization_endpoints.create_organization(
            OrganizationCreate(
                name=name,
                sector_code="other",
                size_code="unknown",
                confirm_duplicate_of=duplicate_id,
            ),
            self.session,
            self.admin,
        )
        self.assertEqual(confirmed.role, "administrator")

    def test_platform_admin_membership_filter_excludes_non_member_organizations(self) -> None:
        eligible = self._create_organization(f"Eligible {uuid4()}")
        unavailable = self._create_organization(f"Unavailable {uuid4()}")
        membership = self.session.scalar(select(OrganizationMembership).where(
            OrganizationMembership.organization_id == unavailable.id,
            OrganizationMembership.user_id == self.admin.id,
        ))
        self.session.delete(membership)
        self.session.flush()

        all_ids = {org.id for org in organization_endpoints.list_organizations(self.session, self.admin)}
        eligible_ids = {org.id for org in organization_endpoints.list_organizations(
            self.session, self.admin, active_memberships_only=True,
        )}
        self.assertIn(unavailable.id, all_ids)
        self.assertIn(eligible.id, eligible_ids)
        self.assertNotIn(unavailable.id, eligible_ids)

    def test_invitation_email_creates_verified_user_and_membership(self) -> None:
        organization = self._create_organization(f"Client {uuid4()}")
        invitee_email = f"representative-{uuid4()}@example.com"
        invitee_id = uuid4()
        raw_token = f"test-token-{uuid4()}-long-enough-for-activation"
        token_hash = hash_invitation_token(raw_token)
        with (
            patch.object(organization_endpoints, "create_invitation_token", return_value=(raw_token, token_hash)),
            patch.object(organization_endpoints, "send_invitation_email") as send_email,
            patch.object(
                auth_endpoint,
                "create_invited_identity",
                return_value=SupabaseIdentity(invitee_id, invitee_email, True),
            ),
        ):
            self._insert_auth_user(invitee_id, invitee_email)
            invitation = organization_endpoints.create_invitation(
                organization.id,
                InvitationCreate(email=invitee_email, role="representative"),
                self.session,
                self.admin,
                Settings(),
            )

        self.assertEqual(invitation.delivery_status, "sent")
        send_email.assert_called_once()
        with patch.object(
            auth_endpoint,
            "create_invited_identity",
            return_value=SupabaseIdentity(invitee_id, invitee_email, True),
        ):
            accept = auth_endpoint.accept_invitation_and_create_profile(
                InvitationAccept(
                    token=raw_token,
                    password="a-secure-test-password-12",
                ),
                self.session,
                Settings(),
            )
        self.assertEqual(accept.role, "representative")

        user = self.session.scalar(select(User).where(User.email == invitation.email))
        self.assertIsNotNone(user)
        self.assertEqual(user.id, invitee_id)

        with self.assertRaises(HTTPException) as replay:
            auth_endpoint.accept_invitation_and_create_profile(
                InvitationAccept(
                    token=raw_token,
                    password="another-secure-password-12",
                ),
                self.session,
                Settings(),
            )
        self.assertIn(replay.exception.status_code, (404, 410))


if __name__ == "__main__":
    unittest.main()
