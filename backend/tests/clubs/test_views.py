import datetime
import inspect
import io
import json
import os
import re
import time
from collections import Counter
from smtplib import SMTPServerDisconnected
from unittest.mock import MagicMock, patch

from dateutil.parser import isoparse
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.signing import TimestampSigner
from django.test import Client, TestCase
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from django.urls import resolve, reverse
from django.utils import timezone
from ics import Calendar

from clubs.filters import DEFAULT_PAGE_SIZE
from clubs.models import (
    Advisor,
    ApplicationCommittee,
    ApplicationCycle,
    ApplicationExtension,
    ApplicationMultipleChoice,
    ApplicationQuestion,
    ApplicationQuestionResponse,
    ApplicationSubmission,
    Asset,
    Badge,
    Category,
    Classification,
    Club,
    ClubApplication,
    ClubApprovalResponseTemplate,
    ClubFair,
    ClubFairRegistration,
    Designation,
    Eligibility,
    Event,
    EventShowing,
    Favorite,
    Major,
    Membership,
    MembershipInvite,
    MembershipRequest,
    OwnershipRequest,
    QuestionAnswer,
    RegistrationQueueSettings,
    School,
    Status,
    Subscribe,
    Tag,
    Testimonial,
    Type,
    ZoomMeetingVisit,
)


class SearchTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        Club.objects.bulk_create(
            [
                Club(
                    code=f"club-{i}",
                    name=f"Club #{i}",
                    active=True,
                    approved=True,
                    visible_to_public=True,
                )
                for i in range(0, 100)
            ]
        )

    def setUp(self):
        self.client = Client()

    def test_random_listing(self):
        self.perform_random_fetch(DEFAULT_PAGE_SIZE)

    def test_random_listing_odd_page(self):
        self.perform_random_fetch(17)

    def test_featured_listing(self):
        self.perform_random_fetch(DEFAULT_PAGE_SIZE, ordering="featured")

    def test_alphabetical_listing(self):
        self.perform_random_fetch(DEFAULT_PAGE_SIZE, ordering="name")

    def perform_random_fetch(self, page_size, ordering="random"):
        # fetch clubs using specified ordering
        resp = self.client.get(
            reverse("clubs-list"),
            {"ordering": ordering, "page": "1", "page_size": str(page_size)},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = resp.json()
        returned_count = data["count"]
        page_count = 1

        clubs = []
        pages = []

        while data["next"] is not None:
            old_results_len = len(data["results"])
            self.assertLessEqual(old_results_len, page_size)
            self.assertGreater(len(data["results"]), 0, pages)

            clubs.extend(data["results"])

            pages.append(sorted([club["code"] for club in data["results"]]))

            resp = self.client.get(data["next"], content_type="application/json")
            self.assertIn(resp.status_code, [200, 201], resp.content)
            data = resp.json()
            page_count += 1

            # if not last page, ensure page size is returned
            if data["next"] is not None:
                self.assertEqual(old_results_len, page_size)

        # add results from last page
        clubs.extend(data["results"])
        pages.append(sorted([club["code"] for club in data["results"]]))

        clubs = sorted([club["code"] for club in clubs])

        # calculate the base truth
        truth = sorted(Club.objects.values_list("code", flat=True))
        truth_counter = Counter(truth)
        clubs_counter = Counter(clubs)
        missing = truth_counter - clubs_counter
        extra = clubs_counter - truth_counter

        # ensure all clubs existing in the complete listing
        detail_text = "\n".join(str(list(sorted(page))) for page in pages)
        self.assertEqual(
            clubs,
            truth,
            f"\nMissing from results: {list(missing.elements())}\n"
            f"Extra in results: {list(sorted(extra.elements()))}\n"
            f"{page_count} pages * {page_size} per page, {returned_count} clubs\n"
            f"\n{detail_text}",
        )

        # ensure returned count is correct
        self.assertEqual(len(clubs), returned_count)


class ClubTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user1 = get_user_model().objects.create_user(
            "bfranklin", "bfranklin@seas.upenn.edu", "test"
        )
        cls.user1.first_name = "Benjamin"
        cls.user1.last_name = "Franklin"
        cls.user1.save()

        cls.user2 = get_user_model().objects.create_user(
            "tjefferson", "tjefferson@seas.upenn.edu", "test"
        )
        cls.user2.first_name = "Thomas"
        cls.user2.last_name = "Jefferson"
        cls.user2.save()

        cls.user3 = get_user_model().objects.create_user(
            "gwashington", "gwashington@wharton.upenn.edu", "test"
        )
        cls.user3.first_name = "George"
        cls.user3.last_name = "Washington"
        cls.user3.save()

        cls.user4 = get_user_model().objects.create_user(
            "barnold", "barnold@wharton.upenn.edu", "test"
        )
        cls.user4.first_name = "Benedict"
        cls.user4.last_name = "Arnold"
        cls.user4.save()

        cls.user5 = get_user_model().objects.create_user(
            "jadams", "jadams@sas.upenn.edu", "test"
        )
        cls.user5.first_name = "John"
        cls.user5.last_name = "Adams"
        cls.user5.is_staff = True
        cls.user5.is_superuser = True
        cls.user5.save()

        Tag.objects.create(name="Graduate")
        Tag.objects.create(name="Undergraduate")

        cls.category1 = Category.objects.create(name="Academic & Pre-Professional")
        cls.classification1, _ = Classification.objects.get_or_create(
            symbol="G", defaults={"name": "Graduate"}
        )

        cls.status1 = Status.objects.create(name="Active")
        cls.type1 = Type.objects.create(
            name="Department-Sponsored Progam", symbol="DSP"
        )
        cls.eligibility1 = Eligibility.objects.create(name="Undergraduate")

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.reapproval_queue_open = True
        queue_settings.new_approval_queue_open = True
        queue_settings.save()

    def setUp(self):
        cache.clear()  # clear the cache between tests

        self.client = Client()

        self.club1 = Club.objects.create(
            code="test-club",
            name="Test Club",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="example@example.com",
            visible_to_public=True,
        )

        self.wc = Club.objects.create(
            code="wharton-council",
            name="Wharton Council",
            approved=True,
            active=True,
            email="example@example.com",
            visible_to_public=True,
        )

        # some tests (e.g. directory) implicitly assume some constant number of clubs
        self.NUM_CLUBS = 2

        self.wc_badge = Badge.objects.create(
            org=self.wc,
            label="Wharton Council",
            description="Wharton Council",
        )

        self.event1 = Event.objects.create(
            code="test-event",
            club=self.club1,
            name="Test Event",
            url="https://zoom.us/j/4880003126",
        )

        self.event_showing1 = EventShowing.objects.create(
            event=self.event1,
            start_time=timezone.now() + timezone.timedelta(days=2),
            end_time=timezone.now() + timezone.timedelta(days=3),
        )

        self.question1 = QuestionAnswer.objects.create(
            club=self.club1,
            question="What is your name?",
            answer=None,
            approved=False,
            author=self.user1,
        )

        self.question2 = QuestionAnswer.objects.create(
            club=self.club1,
            question="What is your favorite color?",
            answer="Blue",
            approved=True,
            author=self.user2,
            responder=self.user1,
        )

        self.advisor_admin = Advisor.objects.create(
            name="Anonymous Avi",
            phone="+12025550133",
            club=self.club1,
            visibility=Advisor.ADVISOR_VISIBILITY_ADMIN,
        )

        self.advisor_students = Advisor.objects.create(
            name="Reclusive Rohan",
            phone="+12025550133",
            club=self.club1,
            visibility=Advisor.ADVISOR_VISIBILITY_STUDENTS,
        )

        self.advisor_public = Advisor.objects.create(
            name="Jocular Julian",
            phone="+12025550133",
            club=self.club1,
            visibility=Advisor.ADVISOR_VISIBILITY_ALL,
        )

    def constitution_upload(self, name="constitution.pdf"):
        return SimpleUploadedFile(
            name, b"test constitution", content_type="application/pdf"
        )

    def club_registration_data(self, overrides=None, **extra):
        data = {
            "code": "penn-labs",
            "name": "Penn Labs",
            "description": "This is an example description.",
            "email": "example@example.com",
            "category.name": "Academic & Pre-Professional",
            "classification.name": "Graduate",
            "constitution": self.constitution_upload(),
        }
        if overrides:
            data.update(overrides)
        data.update(extra)
        return data

    def test_directory(self):
        """
        Test retrieving the club directory.
        """
        resp = self.client.get(reverse("clubs-directory"))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(len(resp.data), self.NUM_CLUBS)

    def test_advisor_visibility(self):
        """
        Tests each tier of advisor visibility.
        """
        # Anonymous view
        self.client.logout()
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(len(resp.data["advisor_set"]), 1)
        self.assertEqual(resp.data["advisor_set"][0]["name"], "Jocular Julian")

        # Student view
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(len(resp.data["advisor_set"]), 2)
        sorted_advisors = sorted(
            [advisor["name"] for advisor in resp.data["advisor_set"]]
        )
        self.assertEqual(sorted_advisors, ["Jocular Julian", "Reclusive Rohan"])

        # Admin view
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(len(resp.data["advisor_set"]), 3)
        sorted_advisors = sorted(
            [advisor["name"] for advisor in resp.data["advisor_set"]]
        )
        self.assertEqual(
            sorted_advisors, ["Anonymous Avi", "Jocular Julian", "Reclusive Rohan"]
        )

    def test_contact_info_hidden_from_anonymous(self):
        """
        Club, member, and advisor contact info is never shown to anonymous users,
        even if the club or advisor has made it public. Every field is populated, so
        anonymous nulls mean hidden rather than missing.
        """
        self.club1.email = "contact@example.com"
        self.club1.email_public = True
        self.club1.save()
        Advisor.objects.create(
            name="John Smith",
            email="john.smith@example.com",
            phone="+12025550199",
            club=self.club1,
            visibility=Advisor.ADVISOR_VISIBILITY_ALL,
        )
        member = get_user_model().objects.create_user(
            "jsmith", "jane.smith@example.com", "test", first_name="Jane"
        )
        Membership.objects.create(club=self.club1, person=member, public=True)

        # Anonymous view
        self.client.logout()
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(resp.data["email"], "Hidden")
        advisor = next(a for a in resp.data["advisor_set"] if a["name"] == "John Smith")
        self.assertIsNone(advisor["email"])
        self.assertIsNone(advisor["phone"])
        self.assertTrue(all(m["email"] is None for m in resp.data["members"]))

        resp = self.client.get(reverse("clubs-list"))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = next(c for c in resp.data if c["code"] == self.club1.code)
        self.assertEqual(club["email"], "Hidden")

        # Signed-in view
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(resp.data["email"], "contact@example.com")
        advisor = next(a for a in resp.data["advisor_set"] if a["name"] == "John Smith")
        self.assertEqual(advisor["email"], "john.smith@example.com")
        self.assertEqual(advisor["phone"], "+12025550199")
        self.assertIn(
            "jane.smith@example.com", [m["email"] for m in resp.data["members"]]
        )

    def test_advisor_viewset(self):
        # Make sure we can't view advisors via the viewset if not authed
        self.client.logout()
        resp = self.client.get(reverse("club-advisors-list", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [400, 403], resp.content)
        self.assertIn("detail", resp.data)

        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(reverse("club-advisors-list", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [400, 403], resp.content)
        self.assertIn("detail", resp.data)

        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(reverse("club-advisors-list", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(len(resp.data), 3)

    def test_club_membership_visibility(self):
        Membership.objects.create(
            club=self.club1,
            person=self.user1,
            role=Membership.ROLE_OWNER,
            public=True,
        )
        Membership.objects.create(
            club=self.club1,
            person=self.user2,
            role=Membership.ROLE_MEMBER,
            public=False,
        )

        self.client.logout()
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data.get("members", []), [])

        self.client.login(username=self.user4.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        usernames = [member.get("username") for member in data.get("members", [])]
        self.assertEqual(usernames, [self.user1.username])

        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(len(data.get("members", [])), 2)

        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(len(data.get("members", [])), 2)

    def test_club_members_endpoint_visibility(self):
        """
        The members endpoint follows the same visibility rules as the club detail.
        """
        Membership.objects.create(
            club=self.club1, person=self.user1, role=Membership.ROLE_OWNER
        )
        Membership.objects.create(club=self.club1, person=self.user2, public=False)
        Membership.objects.create(club=self.club1, person=self.user3, active=False)
        url = reverse("club-members-list", args=(self.club1.code,))

        # anonymous users cannot list members
        self.client.logout()
        resp = self.client.get(url)
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # non-members only see active, public members
        self.client.login(username=self.user4.username, password="test")
        resp = self.client.get(url)
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual([m["username"] for m in resp.data], [self.user1.username])

        # members and admins see everyone
        for user in [self.user1, self.user5]:
            self.client.login(username=user.username, password="test")
            resp = self.client.get(url)
            self.assertIn(resp.status_code, [200, 201], resp.content)
            self.assertEqual(len(resp.data), 3)

    def test_club_upload(self):
        """
        Test uploading a club logo.
        """
        self.client.login(username=self.user5.username, password="test")

        # empty image throws an error
        resp = self.client.post(reverse("clubs-upload", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # successful image upload
        resp = self.client.post(
            reverse("clubs-upload", args=(self.club1.code,)), {"file": io.BytesIO(b"")}
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure image url is set
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 204], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(data["image_url"])

        # ensure cleanup doesn't throw error
        self.club1.delete()

    def test_club_file_upload(self):
        """
        Test uploading a file to the club.
        """
        self.client.login(username=self.user5.username, password="test")

        # successful file upload
        resp = self.client.post(
            reverse("clubs-upload-file", args=(self.club1.code,)),
            {"file": io.BytesIO(b"")},
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.post(
            reverse("clubs-upload-file", args=(self.club1.code,)),
            {
                "file": self.constitution_upload(),
                "is_constitution": "true",
            },
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        asset = Asset.objects.get(pk=resp.json()["id"])
        self.assertTrue(resp.json()["is_constitution"])
        self.club1.refresh_from_db()
        self.assertEqual(self.club1.constitution_id, asset.id)
        self.assertEqual(self.club1.constitution.file.name, asset.file.name)

        resp = self.client.get(reverse("club-assets-list", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200], resp.content)
        serialized_assets = resp.json()
        self.assertEqual(
            {item["id"]: item["is_constitution"] for item in serialized_assets},
            {item["id"]: item["id"] == asset.id for item in serialized_assets},
        )

        asset_count = Asset.objects.count()
        resp = self.client.post(
            reverse("clubs-upload-file", args=(self.club1.code,)),
            {
                "file": self.constitution_upload("constitution.txt"),
                "is_constitution": "true",
            },
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("constitution", resp.json())
        self.assertEqual(Asset.objects.count(), asset_count)

        resp = self.client.delete(
            reverse("club-assets-detail", args=(self.club1.code, asset.id))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)
        self.club1.refresh_from_db()
        self.assertIsNone(self.club1.constitution)

        # ensure cleanup doesn't throw error
        self.club1.delete()

    def test_club_qr(self):
        """
        Test generating a club fair QR code image.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.get(reverse("clubs-qr", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)

    def test_club_subscription(self):
        """
        Test retrieving the list of club subscribers.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.get(reverse("clubs-subscription", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)

    def test_clubs_notes_about(self):
        """
        Test retrieving the list of notes about a club.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.get(reverse("clubs-notes-about", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 201], resp.content)

    def test_event_upload(self):
        """
        Test uploading an event image.
        """
        self.client.login(username=self.user5.username, password="test")

        # successful image upload
        resp = self.client.post(
            reverse("club-events-upload", args=(self.club1.code, self.event1.id)),
            {"image": io.BytesIO(b"")},
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure cleanup doesn't throw error
        self.event1.delete()

    def test_user_views(self):
        """
        Test retrieving and updating user settings.
        """
        self.client.login(username=self.user5.username, password="test")

        # add a membership
        Membership.objects.create(person=self.user5, club=self.club1)

        # add a favorite
        Favorite.objects.create(person=self.user5, club=self.club1)

        # add some schools
        School.objects.create(name="Wharton", is_graduate=False)
        School.objects.create(name="Engineering", is_graduate=False)

        # retrieve user
        resp = self.client.get(reverse("settings-detail"))
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # update user
        resp = self.client.patch(reverse("settings-detail"))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))

        for field in ["username", "email"]:
            self.assertIn(field, data)

        # update user with fields
        # user field should not be updated
        given_year = timezone.now().year
        resp = self.client.patch(
            reverse("settings-detail"),
            {
                "user": self.user1.id,
                "graduation_year": given_year,
                "school": [{"name": "Wharton"}, {"name": "Engineering"}],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure fields have been updated
        resp = self.client.get(reverse("settings-detail"))
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data["graduation_year"], given_year)
        self.assertEqual(
            set([s["name"] for s in data["school"]]), {"Wharton", "Engineering"}
        )

    def test_superuser_views(self):
        """
        Test performing club/membership operations as a superuser.
        """
        self.client.login(username=self.user5.username, password="test")

        # create club as superuser
        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(description="We code stuff."),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # add member as superuser
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("club-members-list", args=("penn-labs",)),
            {"person": self.user2.pk, "role": Membership.ROLE_OFFICER},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # remove member as superuser
        resp = self.client.delete(
            reverse("club-members-detail", args=("penn-labs", self.user2.username))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        # delete club as superuser
        resp = self.client.delete(reverse("clubs-detail", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_subscribe_views(self):
        """
        Test listing/adding/deleting subscriptions.
        """
        self.client.login(username=self.user1.username, password="test")

        # add subscription
        resp = self.client.post(reverse("subscribes-list"), {"club": self.club1.code})
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # attempt to add existing subscription
        resp = self.client.post(reverse("subscribes-list"), {"club": self.club1.code})
        self.assertIn(resp.status_code, [400], resp.content)

        # list subscriptions
        resp = self.client.get(reverse("subscribes-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(data)

        # delete subscription
        resp = self.client.delete(reverse("subscribes-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_favorite_views(self):
        """
        Test listing/adding/deleting favorites.
        """
        self.client.login(username=self.user1.username, password="test")

        # add favorite
        resp = self.client.post(reverse("favorites-list"), {"club": self.club1.code})
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # attempt to add existing favorite
        resp = self.client.post(reverse("favorites-list"), {"club": self.club1.code})
        self.assertIn(resp.status_code, [400], resp.content)

        # list favorites
        resp = self.client.get(reverse("favorites-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(data)

        # other people shouldn't see your favorites
        self.client.login(username=self.user4.username, password="test")
        resp = self.client.get(reverse("favorites-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertFalse(data)

        # delete favorite
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.delete(reverse("favorites-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_event_list(self):
        """
        Test listing club events.
        """
        self.client.login(username=self.user5.username, password="test")

        e2_start = timezone.now() - timezone.timedelta(days=3)
        e2_end = timezone.now() - timezone.timedelta(days=2)
        ev2 = Event.objects.create(
            code="test-event-2",
            club=self.club1,
            name="Past Test Event 2",
            type=Event.FAIR,
        )
        _ = EventShowing.objects.create(
            event=ev2,
            start_time=e2_start,
            end_time=e2_end,
        )
        ev3 = Event.objects.create(
            code="test-event-3",
            club=self.club1,
            name="Present Test Event 3",
            type=Event.FAIR,
        )
        _ = EventShowing.objects.create(
            event=ev3,
            start_time=timezone.now() - timezone.timedelta(days=3),
            end_time=timezone.now() + timezone.timedelta(days=2),
        )

        self.event1.type = Event.FAIR
        self.event1.save()

        # test global event
        global_event = Event.objects.create(
            code="test-event-4",
            club=None,
            name="Test Global Event",
            type=Event.OTHER,
        )
        _ = EventShowing.objects.create(
            event=global_event,
            start_time=timezone.now() + timezone.timedelta(days=2),
            end_time=timezone.now() + timezone.timedelta(days=3),
        )

        # list events without a club to namespace.
        now = timezone.now()
        resp = self.client.get(
            reverse("events-list"),
            {"latest_end_time__gte": now},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertEqual(len(resp.data), 3, resp.content)

        # list events with a filter
        resp = self.client.get(
            reverse("events-list"),
            {
                "earliest_start_time__gte": e2_start.isoformat(),
                "latest_end_time__lte": e2_end.isoformat(),
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertEqual(1, len(resp.data), resp.data)

    def test_event_update_fair(self):
        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user1.username, password="test")

        # cannot change non-fair event to fair event
        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, self.event1.pk)),
            {"type": Event.FAIR},
            content_type="application/json",
        )
        self.assertFalse(200 <= resp.status_code < 300, resp.data)

        e2 = Event.objects.create(
            code="test-event-2",
            club=self.club1,
            name="Past Test Event 2",
            type=Event.FAIR,
        )

        _ = EventShowing.objects.create(
            event=e2,
            start_time=timezone.now() - timezone.timedelta(days=3),
            end_time=timezone.now() + timezone.timedelta(days=2),
        )

        # cannot change fair event to non-fair event
        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, e2.pk)),
            {"type": Event.RECRUITMENT},
            content_type="application/json",
        )
        self.assertFalse(200 <= resp.status_code < 300, resp.data)

        # test can change other properties
        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, e2.pk)),
            {"name": "New name for event"},
            content_type="application/json",
        )
        self.assertTrue(200 <= resp.status_code < 300, resp.data)

        # can only change link for non activities fair
        e2.type = Event.OTHER
        e2.save()

        # test google zoom link parsing
        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, e2.pk)),
            {"url": "https://www.google.com/url?q=https://upenn.zoom.us/j/123456789"},
            content_type="application/json",
        )
        self.assertTrue(200 <= resp.status_code < 300, resp.data)
        e2.refresh_from_db()
        self.assertEqual(e2.url, "https://upenn.zoom.us/j/123456789")

        # revert that
        e2.type = Event.FAIR
        e2.save()

        # ensure we can't delete the event as a normal user
        resp = self.client.delete(
            reverse("club-events-detail", args=(self.club1.code, e2.pk))
        )
        self.assertIn(resp.status_code, [400, 401, 403], resp.data)
        self.assertTrue(Event.objects.filter(pk=e2.pk).exists())

    def test_event_favorited_users(self):
        """
        Test retrieving the correct set of events from the ICS endpoint.
        """
        # create 6 clubs
        Club.objects.bulk_create(
            [
                Club(code=f"club-{i}", name=f"Club #{i}", active=True, approved=True)
                for i in range(1, 7)
            ]
        )
        # add 4 clubs to user 1's favorite set
        Favorite.objects.bulk_create(
            [
                Favorite(person=self.user1, club=Club.objects.get(code=f"club-{i + 1}"))
                for i in range(4)
            ]
        )

        # add 2, different clubs to user 2's favorite set
        Favorite.objects.bulk_create(
            [
                Favorite(
                    person=self.user2, club=Club.objects.get(code=f"club-{i + 4 + 1}")
                )
                for i in range(2)
            ]
        )

        st = timezone.now() + timezone.timedelta(days=2)
        et = timezone.now() + timezone.timedelta(days=3)
        # add one event for every club
        _ = Event.objects.bulk_create(
            [
                Event(
                    code=f"{i}",
                    name=f"Test Event for #{i}",
                    club=Club.objects.get(code=f"club-{i}"),
                )
                for i in range(1, 7)
            ]
        )

        # Add showings for the events
        EventShowing.objects.bulk_create(
            [
                EventShowing(
                    event=Event.objects.get(code=f"{i}"),
                    start_time=st,
                    end_time=et,
                )
                for i in range(1, 7)
            ]
        )

        # add an event outside the 30-day window
        bad_event = Event.objects.create(
            code="test-event-6",
            name="Test Bad Event for Club 1",
            club=Club.objects.get(code="club-1"),
        )
        EventShowing.objects.create(
            event=bad_event,
            start_time=timezone.now() - timezone.timedelta(days=33),
            end_time=timezone.now() - timezone.timedelta(days=32),
        )

        # get user1's favorite set and compare results
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(
            reverse("favorites-calendar", args=(self.user1.profile.uuid_secret,))
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)

        cal = Calendar(resp.content.decode("utf8"))
        actual = sorted([ev.name for ev in cal.events])
        expected = sorted(
            [f"Club #{k + 1} - Test Event for #{k + 1}" for k in range(4)]
        )
        self.assertEqual(actual, expected)

    def test_retrieve_ics_url(self):
        """
        Test retrieving the ICS URL from the endpoint.
        """
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("user-uuid"))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertIn("url", resp.data, resp.content)

    def test_event_create_update_delete(self):
        """
        Test creating, updating, and deleting a club event as a normal user.
        """
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        # add user as officer
        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # add event
        resp = self.client.post(
            reverse("club-events-list", args=(self.club1.code,)),
            {
                "name": "Interest Meeting",
                "description": "Interest Meeting on Friday!",
                "location": "JMHH G06",
                "type": Event.RECRUITMENT,
                "start_time": timezone.now().isoformat(),
                "end_time": (timezone.now() + timezone.timedelta(hours=1)).isoformat(),
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        id = json.loads(resp.content)["id"]

        # ensure event exists
        self.assertEqual(Event.objects.filter(name="Interest Meeting").count(), 1)
        self.assertEqual(Event.objects.get(name="Interest Meeting").creator, self.user4)

        # update event
        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, id)),
            {
                "name": "Awesome Interest Meeting",
                "description": "Interest meeting is actually on Sunday!",
                "location": "JMHH 256",
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure event is updated
        self.assertEqual(Event.objects.get(id=id).name, "Awesome Interest Meeting")

        # delete event
        resp = self.client.delete(
            reverse("club-events-detail", args=(self.club1.code, id))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_recurring_event_create(self):
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        # add user as officer
        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # set event start and end dates
        start_time = timezone.now() - datetime.timedelta(days=3)
        end_time = start_time + datetime.timedelta(hours=2)
        end_date = start_time + datetime.timedelta(days=15)
        offset = 7

        # add recurring event
        resp = self.client.post(
            reverse("club-events-list", args=(self.club1.code,)),
            {
                "name": "Interest Recurring Meeting",
                "description": "Interest Meeting on every Friday!",
                "location": "JMHH G06",
                "type": Event.RECRUITMENT,
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "offset": offset,
                "end_date": end_date.isoformat(),
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertEqual(resp.data["name"], "Interest Recurring Meeting")

        # ensure event exists
        events = Event.objects.filter(name="Interest Recurring Meeting")
        self.assertEqual(events.count(), 1)

        # ensure recurring event showings exist
        showings = EventShowing.objects.filter(event=events.first())
        self.assertEqual(showings.count(), 3)

        for i, showing in enumerate(showings.order_by("start_time")):
            expected_start_time = start_time + datetime.timedelta(days=offset * i)
            expected_end_time = end_time + datetime.timedelta(days=offset * i)
            self.assertEqual(showing.event, events.first())
            self.assertEqual(showing.start_time, expected_start_time)
            self.assertEqual(showing.end_time, expected_end_time)

    def test_testimonials(self):
        """
        Test creating, listing, and deleting testimonials.
        """
        self.client.login(username=self.user5.username, password="test")

        # add some testimonials
        for i in range(3):
            resp = self.client.post(
                reverse("club-testimonials-list", args=(self.club1.code,)),
                {"text": f"This is testimonial #{i}!"},
                content_type="application/json",
            )
            self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure testimonials exist
        testimonials = Testimonial.objects.filter(club__code=self.club1.code)
        self.assertEqual(testimonials.count(), 3)

        # list testimonials
        resp = self.client.get(
            reverse("club-testimonials-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        # delete testimonials
        for testimonial in testimonials:
            resp = self.client.delete(
                reverse(
                    "club-testimonials-detail", args=(self.club1.code, testimonial.id)
                )
            )
            self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_member_views(self):
        """
        Test listing, adding, and removing members.
        """
        self.client.login(username=self.user5.username, password="test")

        # create club
        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(description="We code stuff."),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # list members
        resp = self.client.get(reverse("club-members-list", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data[0]["name"], self.user5.get_full_name())

        # add member should fail with insufficient permissions
        self.client.logout()

        resp = self.client.post(
            reverse("club-members-list", args=("penn-labs",)),
            {"person": self.user2.pk, "role": Membership.ROLE_OWNER},
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [400, 403], resp.content)

        # add member
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("club-members-list", args=("penn-labs",)),
            {"person": self.user2.pk, "role": Membership.ROLE_OFFICER},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.post(
            reverse("club-members-list", args=("penn-labs",)),
            {"person": self.user3.pk, "role": Membership.ROLE_MEMBER},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        self.assertEqual(Club.objects.get(code="penn-labs").members.count(), 3)
        self.assertEqual(
            Membership.objects.get(person=self.user2, club__code="penn-labs").role,
            Membership.ROLE_OFFICER,
        )

        # list member
        resp = self.client.get(reverse("club-members-list", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        for item in data:
            self.assertIn("name", item)
            self.assertIn("email", item)
            self.assertIn("role", item)

        # list member as outsider, with all users having show profiles off
        for mship in Membership.objects.filter(club__code="penn-labs"):
            prof = mship.person.profile
            prof.show_profile = False
            prof.save()

        self.client.login(username=self.user4.username, password="test")
        resp = self.client.get(reverse("club-members-list", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(data)
        # ensure emails are hidden
        for item in data:
            self.assertFalse(item.get("email", None))

        # anonymous users cannot list members
        self.client.logout()
        resp = self.client.get(reverse("club-members-list", args=("penn-labs",)))
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # delete member should fail with insufficient permissions
        self.client.login(username=self.user2.username, password="test")

        resp = self.client.delete(
            reverse("club-members-detail", args=("penn-labs", self.user5.username)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # delete member should fail for people not in club
        self.client.login(username=self.user4.username, password="test")
        resp = self.client.delete(
            reverse("club-members-detail", args=("penn-labs", self.user5.username)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # cannot add self to a club that you're not in
        resp = self.client.post(
            reverse("club-members-list", args=("penn-labs",)),
            {"person": self.user4.pk, "role": Membership.ROLE_MEMBER},
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # modify self to higher role should fail with insufficient permissions
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.patch(
            reverse("club-members-detail", args=("penn-labs", self.user2.username)),
            {"role": Membership.ROLE_OWNER},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # promote member
        resp = self.client.patch(
            reverse("club-members-detail", args=("penn-labs", self.user3.username)),
            {"title": "Treasurer", "role": Membership.ROLE_OFFICER},
            content_type="application/json",
        )

        self.assertEqual(
            Membership.objects.get(person=self.user3, club__code="penn-labs").title,
            "Treasurer",
        )

        # delete member
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.delete(
            reverse("club-members-detail", args=("penn-labs", self.user2.username)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        # ensure cannot demote self if only owner and not superuser
        self.user5.is_superuser = False
        self.user5.save()

        resp = self.client.patch(
            reverse("club-members-detail", args=("penn-labs", self.user5.username)),
            {"role": Membership.ROLE_OFFICER},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # ensure cannot delete self if only owner
        resp = self.client.delete(
            reverse("club-members-detail", args=("penn-labs", self.user5.username)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_membership_auth(self):
        Membership.objects.create(club=self.club1, person=self.user1)
        self.client.login(username=self.user1.username, password="test")
        bad_tries = [{"title": "Supreme Leader"}, {"role": Membership.ROLE_OFFICER}]
        for bad in bad_tries:
            resp = self.client.patch(
                reverse(
                    "club-members-detail", args=(self.club1.code, self.user1.username)
                ),
                bad,
                content_type="application/json",
            )
            self.assertIn(resp.status_code, [400, 403], resp.content)

        good_tries = [
            {"active": True},
            {"active": False},
        ]
        for good in good_tries:
            resp = self.client.patch(
                reverse(
                    "club-members-detail", args=(self.club1.code, self.user1.username)
                ),
                good,
                content_type="application/json",
            )
            self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.delete(
            reverse("club-members-detail", args=(self.club1.code, self.user1.username))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

    def test_global_manager_can_edit_membership_without_local_membership(self):
        membership = Membership.objects.create(club=self.club1, person=self.user1)
        self.user4.user_permissions.add(
            Permission.objects.get(
                codename="manage_club", content_type__app_label="clubs"
            )
        )
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.patch(
            reverse("club-members-detail", args=(self.club1.code, self.user1.username)),
            {"title": "Treasurer", "role": Membership.ROLE_OFFICER},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        membership.refresh_from_db()
        self.assertEqual(membership.title, "Treasurer")
        self.assertEqual(membership.role, Membership.ROLE_OFFICER)

    def test_admin_notes_require_global_manage_club(self):
        Membership.objects.create(
            club=self.club1, person=self.user1, role=Membership.ROLE_OWNER
        )
        notes_url = reverse("adminnotes-list", args=(self.club1.code,))

        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            notes_url,
            {"title": "Owner note", "content": "Not an admin note"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        self.user2.user_permissions.add(
            Permission.objects.get(
                codename="manage_club", content_type__app_label="clubs"
            )
        )
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            notes_url,
            {"title": "Review", "content": "Needs follow-up"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        note_url = reverse(
            "adminnotes-detail", args=(self.club1.code, resp.json()["id"])
        )
        resp = self.client.patch(
            note_url,
            {"content": "Reviewed"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        resp = self.client.get(notes_url)
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()[0]["content"], "Reviewed")

        resp = self.client.delete(note_url)
        self.assertEqual(resp.status_code, 204, resp.content)

    def test_tag_views(self):
        # everyone can view the list of tags
        resp = self.client.get(reverse("tags-list"))
        self.assertIn(resp.status_code, [200], resp.content)

        # ensure that unauthenticated users cannot create tags
        resp = self.client.post(reverse("tags-list"), {"name": "Some Tag"})
        self.assertIn(resp.status_code, [400, 403, 405], resp.content)

        # ensure that unauthenticated users cannot delete tags
        resp = self.client.delete(reverse("tags-detail", args=(1,)))
        self.assertIn(resp.status_code, [400, 403, 405], resp.content)

    def test_club_create_requires_constitution(self):
        """
        Normal users must upload a constitution when registering a club.
        """
        self.client.login(username=self.user4.username, password="test")
        data = self.club_registration_data()
        del data["constitution"]

        resp = self.client.post(
            reverse("clubs-list"),
            data,
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("constitution", resp.json())

    def test_club_create_requires_category_and_classification(self):
        """
        Users must include required taxonomy fields when registering a club.
        """
        self.client.login(username=self.user4.username, password="test")
        data = self.club_registration_data()
        del data["category.name"]
        del data["classification.name"]

        resp = self.client.post(reverse("clubs-list"), data)

        self.assertEqual(resp.status_code, 400, resp.content)
        errors = resp.json()
        self.assertIn("category", errors)
        self.assertIn("classification", errors)
        self.assertNotIn("constitution", errors)

    def test_club_create_rejects_invalid_constitution_extension(self):
        """
        Constitution uploads must be PDF, DOC, or DOCX files.
        """
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                {"constitution": self.constitution_upload("constitution.txt")}
            ),
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("constitution", resp.json())

    def test_club_create_empty(self):
        """
        Test creating a club with empty fields.
        """
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                facebook="",
                twitter="",
                instagram="",
                website="",
                linkedin="",
                github="",
            ),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # continue these tests as not a superuser but still logged in
        self.assertFalse(self.user4.is_superuser)

        # club should start inactive
        club = Club.objects.get(code="penn-labs")
        self.assertFalse(club.active)

        # fetching the club should work
        resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertIn("code", resp.data)
        self.assertEqual(resp.data["code"], "penn-labs")

        # continue without user, make sure club is not visible
        self.client.logout()
        resp = self.client.get(reverse("clubs-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        codes = [club["code"] for club in resp.data]
        self.assertNotIn(club.code, codes)

    def test_club_create_new_approval_queue_closed(self):
        """
        Test creating a club when the new approval queue is closed, but the
        reapproval queue is open.
        """
        self.client.login(username=self.user4.username, password="test")

        # Close new approval queue
        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="new-club",
                name="New Club",
                description="This is a new club.",
                email="newclub@example.com",
            ),
        )

        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("The approval queue is not currently open.", str(resp.content))
        self.assertFalse(Club.objects.filter(code="new-club").exists())

    def test_club_create_new_approval_queue_closed_superuser_can_create(self):
        """
        Superusers can create clubs even when the new approval queue is closed.
        """
        self.client.login(username=self.user5.username, password="test")

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            {
                "code": "super-club",
                "name": "Superuser Club",
                "description": "This is a new club.",
                "email": "superclub@example.com",
            },
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="super-club")
        self.assertFalse(club.approved)
        self.assertEqual(club.approved_by, self.user5)
        self.assertEqual(
            club.approved_comment,
            "Placeholder club - must edit with real details for approval",
        )
        self.assertTrue(club.active)

    def test_club_create_queue_closed_with_approve_permission(self):
        """
        Users with approve_club permission can create clubs when the queue is closed.
        """
        self.client.login(username=self.user4.username, password="test")

        content_type = ContentType.objects.get_for_model(Club)
        perm = Permission.objects.get(
            codename="approve_club", content_type=content_type
        )
        self.user4.user_permissions.add(perm)

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            {
                "code": "approver-club",
                "name": "Approver Club",
                "description": "This is a new club.",
                "email": "approverclub@example.com",
            },
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="approver-club")
        self.assertFalse(club.approved)
        self.assertEqual(club.approved_by, self.user4)
        self.assertEqual(
            club.approved_comment,
            "Placeholder club - must edit with real details for approval",
        )
        self.assertTrue(club.active)

    def test_club_create_queue_closed_superuser_can_choose_to_approve(self):
        self.client.login(username=self.user5.username, password="test")

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="super-approved-club",
                name="Superuser Approved Club",
                description="This is a new club.",
                email="superapprovedclub@example.com",
                approved="true",
            ),
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="super-approved-club")
        self.assertTrue(club.approved)
        self.assertEqual(club.approved_by, self.user5)
        self.assertTrue(club.active)

    def test_club_create_queue_closed_with_approve_permission_can_choose_to_approve(
        self,
    ):
        self.client.login(username=self.user4.username, password="test")

        content_type = ContentType.objects.get_for_model(Club)
        perm = Permission.objects.get(
            codename="approve_club", content_type=content_type
        )
        self.user4.user_permissions.add(perm)

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="approver-approved-club",
                name="Approver Approved Club",
                description="This is a new club.",
                email="approverapprovedclub@example.com",
                approved="true",
            ),
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="approver-approved-club")
        self.assertTrue(club.approved)
        self.assertEqual(club.approved_by, self.user4)
        self.assertTrue(club.active)

    def test_club_create_queue_closed_with_approve_permission_can_choose_to_reject(
        self,
    ):
        self.client.login(username=self.user4.username, password="test")

        content_type = ContentType.objects.get_for_model(Club)
        perm = Permission.objects.get(
            codename="approve_club", content_type=content_type
        )
        self.user4.user_permissions.add(perm)

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.new_approval_queue_open = False
        queue_settings.save()

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="approver-rejected-club",
                name="Approver Rejected Club",
                description="This is a new club.",
                email="approverrejectedclub@example.com",
                approved="false",
            ),
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="approver-rejected-club")
        self.assertFalse(club.approved)
        self.assertEqual(club.approved_by, self.user4)
        self.assertEqual(
            club.approved_comment,
            "Placeholder club - must edit with real details for approval",
        )
        self.assertTrue(club.active)

    def test_club_create_non_admin_cannot_set_approved(self):
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="non-admin-approved-club",
                name="Non Admin Approved Club",
                description="This is a new club.",
                email="nonadminapprovedclub@example.com",
                approved="true",
            ),
        )

        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("approved", resp.json())
        self.assertFalse(Club.objects.filter(code="non-admin-approved-club").exists())

    def test_club_approve(self):
        """
        Test approving an existing unapproved club.
        """
        self.client.login(username=self.user5.username, password="test")

        # mark club as unapproved
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        # approve club
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": True},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure database correctly updated
        self.club1.refresh_from_db()
        self.assertTrue(self.club1.approved)
        self.assertIsNotNone(self.club1.approved_on)
        self.assertIsNotNone(self.club1.approved_by)

    def test_club_approval_comment_rich_text(self):
        """
        Approval comments are sanitized HTML and rendered as HTML in the email.
        """
        self.client.login(username=self.user5.username, password="test")
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {
                "approved": False,
                "approved_comment": (
                    '<p onclick="steal()">Add a <strong>meeting time</strong>.</p>'
                    "<p>See https://example.com</p>"
                    "<script>alert(1)</script>"
                ),
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.club1.refresh_from_db()
        comment = self.club1.approved_comment
        self.assertIn("<p>Add a <strong>meeting time</strong>.</p>", comment)
        self.assertIn('href="https://example.com"', comment)
        self.assertNotIn("onclick", comment)
        self.assertNotIn("<script>", comment)

        html = mail.outbox[-1].alternatives[0].content
        self.assertIn("<p>Add a <strong>meeting time</strong>.</p>", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Add a meeting time.", mail.outbox[-1].body)

        # a comment with no visible text is stored as empty
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": True, "approved_comment": "<p> </p>"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.club1.refresh_from_db()
        self.assertEqual(self.club1.approved_comment, "")
        self.assertNotIn("border-left", mail.outbox[-1].alternatives[0].content)

    def test_club_approval_comment_unsupported_link(self):
        """
        Links whose href is removed by sanitization still save and email as text.
        """
        self.client.login(username=self.user5.username, password="test")
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {
                "approved": False,
                "approved_comment": '<p>Call <a href="tel:+12155551234">OSA</a>.</p>',
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.club1.refresh_from_db()
        self.assertEqual(self.club1.approved_comment, "<p>Call <a>OSA</a>.</p>")
        self.assertIn("Call OSA.", mail.outbox[-1].body)

    def test_club_approval_comment_heading_only(self):
        """
        A comment containing only a heading has visible text, so it is kept.
        """
        self.client.login(username=self.user5.username, password="test")
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        comment = "<h1>Add a meeting time</h1>"
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": False, "approved_comment": comment},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.club1.refresh_from_db()
        self.assertEqual(self.club1.approved_comment, comment)
        self.assertIn(comment, mail.outbox[-1].alternatives[0].content)
        self.assertIn("Add a meeting time", mail.outbox[-1].body)

    def test_club_reject_permission_split_from_approve(self):
        """
        A user with only clubs.reject_club can reject a pending club, but
        cannot approve one. A user with neither permission can do neither.
        """
        content_type = ContentType.objects.get_for_model(Club)
        reject_club = Permission.objects.get(
            codename="reject_club", content_type=content_type
        )
        self.user2.user_permissions.add(reject_club)

        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        self.client.login(username=self.user2.username, password="test")

        # reject-only user cannot approve
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": True, "approved_comment": "Looks great!"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertIsNone(self.club1.approved)

        # reject-only user can reject
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": False, "approved_comment": "Needs more info."},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.club1.refresh_from_db()
        self.assertFalse(self.club1.approved)
        self.assertEqual(self.club1.approved_comment, "Needs more info.")
        self.assertEqual(self.club1.approved_by, self.user2)
        self.assertIsNotNone(self.club1.approved_on)

        # reject-only users cannot reset a rejected club to pending
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": None},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertFalse(self.club1.approved)

        # serializer-coercible boolean values cannot bypass the approval check
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": 1},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertIsNone(self.club1.approved)

        # reject permission only applies to pending clubs
        self.club1.approved = True
        self.club1.approved_comment = "Original comment"
        self.club1.save(update_fields=["approved", "approved_comment"])
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": False, "approved_comment": "Unauthorized rejection"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertTrue(self.club1.approved)

        # ...and does not allow comments to be edited independently
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved_comment": "Tampered comment"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertEqual(self.club1.approved_comment, "Original comment")

        # reject permission does not grant general club editing
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"name": "Renamed By Reviewer"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # ...nor can other fields be smuggled alongside an approval change
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": None, "name": "Renamed By Reviewer"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.club1.refresh_from_db()
        self.assertEqual(self.club1.name, "Test Club")

        # user with neither permission can do neither
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        self.user2.user_permissions.remove(reject_club)
        self.client.login(username=self.user2.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": False, "approved_comment": "Needs more info."},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)

    def test_club_approve_permission_still_grants_rejection(self):
        """
        Splitting out clubs.reject_club must not remove the ability of existing
        clubs.approve_club holders to reject clubs.
        """
        content_type = ContentType.objects.get_for_model(Club)
        self.user2.user_permissions.add(
            Permission.objects.get(codename="approve_club", content_type=content_type)
        )
        self.club1.approved = None
        self.club1.save(update_fields=["approved"])

        self.client.login(username=self.user2.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": False, "approved_comment": "Not this year."},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.club1.refresh_from_db()
        self.assertFalse(self.club1.approved)

    def test_club_officer_can_request_review_without_approval_perms(self):
        """
        Officers reset a rejected club to pending to request another review,
        which must not require any approval permission.
        """
        self.club1.approved = False
        self.club1.save(update_fields=["approved"])
        Membership.objects.create(
            person=self.user2, club=self.club1, role=Membership.ROLE_OFFICER
        )

        self.client.login(username=self.user2.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": None},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.club1.refresh_from_db()
        self.assertIsNone(self.club1.approved)

        # but officers still cannot write the approval comment themselves
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved_comment": "Approved by me"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # DRF coerces numeric and string boolean values after permission checks;
        # officers still must not be able to use those forms to self-approve.
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"approved": 1},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.club1.refresh_from_db()
        self.assertIsNone(self.club1.approved)

    def test_club_display_after_deactivation_for_permissioned_vs_non_permissioned(self):
        """
        Test club retrieval after deactivation script runs. Non-permissioned users
        should see the last approved version of the club. Permissioned users (e.g.
        admins, club members) should see the most up-to-date version.
        """
        # club is approved before deactivation
        self.assertTrue(self.club1.approved)

        call_command("deactivate", "--force")

        club = self.club1
        club.refresh_from_db()

        # after deactivation, club should not be approved and should not have approver
        self.assertIsNone(club.approved)
        self.assertIsNone(club.approved_by)

        # non-permissioned users should see the last approved version
        non_admin_resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertEqual(non_admin_resp.status_code, 200)
        non_admin_data = non_admin_resp.json()
        self.assertTrue(non_admin_data["approved"])

        # permissioned users should see the club as it is in the DB
        self.client.login(username=self.user5.username, password="test")
        admin_resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertEqual(admin_resp.status_code, 200)
        admin_data = admin_resp.json()
        self.assertIsNone(admin_data["approved"])
        self.client.logout()

        cache.clear()

        # reversing the order of operations shouldn't change anything
        self.client.login(username=self.user5.username, password="test")
        admin_resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertEqual(admin_resp.status_code, 200)
        admin_data = admin_resp.json()
        self.assertIsNone(admin_data["approved"])
        self.client.logout()

        non_admin_resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertEqual(non_admin_resp.status_code, 200)
        non_admin_data = non_admin_resp.json()
        self.assertTrue(non_admin_data["approved"])

        # club object itself shouldn't have changed
        club.refresh_from_db()
        self.assertFalse(club.active)
        self.assertIsNone(club.approved)

    def test_club_create_url_sanitize(self):
        """
        Test creating clubs with malicious URLs.
        """
        self.client.login(username=self.user5.username, password="test")

        exploit_string = "javascript:alert(1)"

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                name="Bad Club",
                facebook=exploit_string,
                twitter=exploit_string,
                instagram=exploit_string,
                website=exploit_string,
                linkedin=exploit_string,
                github=exploit_string,
            ),
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_create_description_sanitize_good(self):
        """
        Ensure that descriptions are properly sanitized.
        """
        test_good_string = """<p>Here\'s some <b>bold</b>, <i>italic</i>,
<u>underline</u>, and a <a href=\"http://example.com\">link</a>.<br></p>
<ul>
    <li>One</li>
    <li>Two</li>
    <li>Three</li>
</ul>
<ol>
    <li>One</li>
    <li>Two</li>
    <li>Three</li>
</ol>
<img src=\"/test.png\">"""

        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(description=test_good_string),
        )
        cache.clear()
        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.get(reverse("clubs-detail", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)

        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data["description"], test_good_string)

    def test_club_create_description_sanitize_bad(self):
        """
        Ensure that descriptions are properly sanitized.
        """
        test_bad_string = '<script>alert(1);</script><img src="javascript:alert(1)">'

        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(description=test_bad_string),
        )
        cache.clear()
        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.get(reverse("clubs-detail", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)

        data = json.loads(resp.content.decode("utf-8"))
        self.assertNotIn("<script>", data["description"])
        self.assertNotIn("javascript:", data["description"])

    def test_club_create_no_input(self):
        """
        Passing in no data should result in a bad request.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"), {}, content_type="application/json"
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_create_nonexistent_tag(self):
        """
        Creating a club with nonexistent tags should throw an error.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            {
                "name": "Penn Labs",
                "description": "We code stuff.",
                "email": "contact@pennlabs.org",
                "tags": [{"name": "totally definitely nonexistent tag"}],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 404], resp.content)

    def test_club_create_no_auth(self):
        """
        Creating a club without authentication should result in an error.
        """
        resp = self.client.post(
            reverse("clubs-list"),
            {
                "name": "Penn Labs",
                "description": "We code stuff.",
                "email": "contact@pennlabs.org",
                "facebook": "966590693376781",
                "twitter": "@Penn",
                "instagram": "@uofpenn",
                "tags": [],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_create(self):
        """
        Test properly creating a club.
        """
        tag1 = Tag.objects.create(name="Wharton")
        tag2 = Tag.objects.create(name="Engineering")

        badge1 = Badge.objects.create(label="SAC Funded", purpose="org")
        school1 = School.objects.create(name="Engineering", is_graduate=False)
        School.objects.create(name="Wharton", is_graduate=False)

        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            {
                "name": "Penn Labs",
                "description": "We code stuff.",
                "badges": [{"label": "SAC Funded"}],
                "tags": [
                    {"name": tag1.name},
                    {"name": tag2.name},
                    {"name": "Graduate"},
                ],
                "target_schools": [{"id": school1.id}],
                "email": "example@example.com",
                "category": {"name": "Academic & Pre-Professional"},
                "classification": {"name": "Graduate"},
                "facebook": "https://www.facebook.com/groups/966590693376781/"
                + "?ref=nf_target&fref=nf",
                "twitter": "https://twitter.com/Penn",
                "instagram": "https://www.instagram.com/uofpenn/?hl=en",
                "website": "https://pennlabs.org",
                "linkedin": "https://www.linkedin.com"
                "/school/university-of-pennsylvania/",
                "youtube": "https://youtu.be/dQw4w9WgXcQ",
                "github": "https://github.com/pennlabs",
                "status": {"name": self.status1.name},
                "type": {"name": self.type1.name},
                "eligibility": [{"name": self.eligibility1.name}],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure club was actually created
        club_obj = Club.objects.filter(name="Penn Labs").first()
        self.assertTrue(club_obj)
        self.assertEqual(Membership.objects.filter(club=club_obj).count(), 1)
        self.assertEqual(club_obj.members.count(), 1)
        self.assertEqual(club_obj.target_schools.count(), 1)

        # ensure lookup returns the correct information
        resp = self.client.get(reverse("clubs-detail", args=("penn-labs",)))
        self.assertIn(resp.status_code, [200], resp.content)

        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data["code"], "penn-labs")
        self.assertEqual(data["name"], "Penn Labs")
        self.assertEqual(data["description"], "We code stuff.")
        self.assertTrue(data["tags"], data)
        self.assertEqual(data["members"][0]["name"], self.user5.get_full_name())

        for link in [
            "facebook",
            "twitter",
            "instagram",
            "website",
            "github",
            "youtube",
        ]:
            self.assertIn(link, data)

        self.assertEqual(club_obj.badges.count(), 1)
        self.assertEqual(club_obj.badges.all()[0].label, badge1.label)

    def test_club_create_non_superuser_no_admin_fields(self):
        """Test that non-superusers cannot set admin-only fields"""
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                {
                    # admin fields
                    "status.name": self.status1.name,
                    "type.name": self.type1.name,
                    "eligibility[0]name": self.eligibility1.name,
                },
                code="test-club-non-admin",
                name="Test Club Non-Admin",
                description="A test club by non-superuser",
                youtube="https://youtu.be/dQw4w9WgXcQ",
                github="https://github.com/pennlabs",
            ),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # admin fields aren't set
        club = Club.objects.filter(name="Test Club Non-Admin").first()
        self.assertIsNone(club.status)
        self.assertIsNone(club.type)
        self.assertEqual(club.eligibility.count(), 0)
        self.assertIsNotNone(club.constitution_id)
        self.assertEqual(club.asset_set.count(), 1)
        self.assertEqual(club.constitution, club.asset_set.get())

        resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertTrue(resp.json()["constitution_url"])

    def test_club_create_duplicate(self):
        """
        Creating a duplicate club should result in an 400 error.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-list"),
            {"name": "Test Club", "tags": []},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_list_search(self):
        """
        Test simple club filtering.
        """
        resp = self.client.get(reverse("clubs-list") + "?search=test")
        self.assertIn(resp.status_code, [200], resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(data)

    def test_club_list_filter(self):
        """
        Test complex club filtering.
        """
        with open(os.devnull, "w") as f:
            call_command("populate", stdout=f)
        Club.objects.update(visible_to_public=True)

        prof_tag_id = Tag.objects.filter(name="Professional").first().id
        athl_tag_id = Tag.objects.filter(name="Athletics").first().id

        # query will be in the format /clubs/?format=json&<query>
        # output should be an exact match in terms of clubs returned
        queries = [
            {"query": "tags=Professional,Athletics", "results": ["pppjo"]},
            {"query": f"tags={prof_tag_id},{athl_tag_id}", "results": ["pppjo"]},
            {
                "query": "tags__or=Professional,Athletics",
                "results": ["harvard-rejects", "empty-club", "pppjo"],
            },
            {"query": "founded__lt=2000", "results": ["pppjo"]},
            {"query": "tags=Professional&founded__lt=2000", "results": ["pppjo"]},
            {"query": "accepting_members=true", "results": ["pppjo", "empty-club"]},
            {
                "query": f"size__or={Club.SIZE_MEDIUM},{Club.SIZE_LARGE}",
                "results": ["pppjo", "lorem-ipsum"],
            },
            {
                "query": f"application_required={Club.OPEN_MEMBERSHIP}",
                "results": ["pppjo"],
            },
        ]

        for query in queries:
            resp = self.client.get(
                f"{reverse('clubs-list')}?format=json&{query['query']}"
            )
            self.assertIn(resp.status_code, [200], resp.content)
            data = json.loads(resp.content.decode("utf-8"))
            codes = [club["code"] for club in data]
            self.assertEqual(set(codes), set(query["results"]), (query, resp.content))

    def test_club_list_classification_group_filter(self):
        """
        Ensure graduate vs undergraduate grouping filters classification variants.
        """
        undergrad = Classification.objects.get_or_create(
            symbol="UG", defaults={"name": "Undergraduate"}
        )[0]
        undergrad_open = Classification.objects.get_or_create(
            symbol="UGo", defaults={"name": "Undergraduate Open"}
        )[0]
        grad_open = Classification.objects.get_or_create(
            symbol="Go", defaults={"name": "Graduate Open"}
        )[0]

        Club.objects.create(
            code="undergrad-club",
            name="Undergrad Club",
            classification=undergrad,
            category=self.category1,
            approved=True,
            active=True,
            email="undergrad@example.com",
            visible_to_public=True,
        )
        Club.objects.create(
            code="undergrad-open-club",
            name="Undergrad Open Club",
            classification=undergrad_open,
            category=self.category1,
            approved=True,
            active=True,
            email="undergrad-open@example.com",
            visible_to_public=True,
        )
        Club.objects.create(
            code="grad-open-club",
            name="Graduate Open Club",
            classification=grad_open,
            category=self.category1,
            approved=True,
            active=True,
            email="grad-open@example.com",
            visible_to_public=True,
        )

        resp = self.client.get(
            reverse("clubs-list"), {"classification_group": "undergraduate"}
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn("undergrad-club", codes)
        self.assertIn("undergrad-open-club", codes)
        self.assertNotIn("test-club", codes)
        self.assertNotIn("grad-open-club", codes)

        resp = self.client.get(
            reverse("clubs-list"), {"classification_group": "graduate"}
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn("test-club", codes)
        self.assertIn("grad-open-club", codes)
        self.assertNotIn("undergrad-club", codes)
        self.assertNotIn("undergrad-open-club", codes)

    def test_club_list_filters_inactive_clubs_for_regular_users(self):
        """
        Test that regular users (non-members, non-officers, non-superusers)
        cannot see inactive clubs in the list.
        """
        # Make club1 inactive
        self.club1.active = False
        self.club1.save()

        # Regular user (not logged in)
        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        # Should not see inactive club
        self.assertNotIn("test-club", codes)
        # Should still see active clubs
        self.assertIn("wharton-council", codes)

        # Regular authenticated user (not member/officer/superuser)
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        # Should not see inactive club
        self.assertNotIn("test-club", codes)
        # Should still see active clubs
        self.assertIn("wharton-council", codes)

        # Restore club1 to active
        self.club1.active = True
        self.club1.save()

    def test_club_list_filters_inactive_clubs_for_members(self):
        """
        Test that members cannot see inactive clubs, even for clubs they're members of.
        """
        # Make club1 inactive
        self.club1.active = False
        self.club1.save()

        # Make user1 a member of club1
        Membership.objects.create(
            person=self.user1,
            club=self.club1,
            role=Membership.ROLE_MEMBER,
        )

        # Login as user1
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]

        # Should NOT see inactive club, even though they're a member
        self.assertNotIn("test-club", codes)
        # Should still see active clubs
        self.assertIn("wharton-council", codes)

        # Restore club1 to active
        self.club1.active = True
        self.club1.save()

    def test_club_list_filters_inactive_clubs_for_officers(self):
        """
        Test that officers are treated as regular users for inactive clubs.
        """
        # Make club1 inactive
        self.club1.active = False
        self.club1.save()

        # Make user1 an officer of club1
        Membership.objects.create(
            person=self.user1,
            club=self.club1,
            role=Membership.ROLE_OFFICER,
        )

        # Login as user1
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]

        # Officers should not see inactive clubs
        self.assertNotIn("test-club", codes)
        # Should still see active clubs
        self.assertIn("wharton-council", codes)

        # Restore club1 to active
        self.club1.active = True
        self.club1.save()

    def test_club_list_shows_all_inactive_clubs_to_superusers(self):
        """
        Test that superusers can see all inactive clubs.
        """
        # Make both clubs inactive
        self.club1.active = False
        self.club1.save()
        self.wc.active = False
        self.wc.save()

        # Login as superuser
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]

        # Should see all inactive clubs
        self.assertIn("test-club", codes)
        self.assertIn("wharton-council", codes)

        # Restore clubs to active
        self.club1.active = True
        self.club1.save()
        self.wc.active = True
        self.wc.save()

    def test_public_visibility_hides_clubs_from_anonymous(self):
        private = Club.objects.create(
            code="private-club",
            name="Private Club",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="private@example.com",
            visible_to_public=False,
        )

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertNotIn(private.code, codes)

        resp = self.client.get(reverse("clubs-detail", args=(private.code,)))
        self.assertEqual(resp.status_code, 404)

        resp = self.client.get(reverse("clubs-list") + "?search=Private")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertNotIn(private.code, codes)

    def test_public_visibility_allows_penn_users(self):
        private = Club.objects.create(
            code="private-club",
            name="Private Club",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="private@example.com",
            visible_to_public=False,
        )

        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("clubs-detail", args=(private.code,)))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["code"], private.code)

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn(private.code, codes)

    def test_public_visibility_allows_authenticated_users(self):
        private = Club.objects.create(
            code="private-club",
            name="Private Club",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="private@example.com",
            visible_to_public=False,
        )

        external = get_user_model().objects.create_user(
            "external", "external@example.com", "test"
        )
        self.client.login(username=external.username, password="test")

        resp = self.client.get(reverse("clubs-detail", args=(private.code,)))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["code"], private.code)

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn(private.code, codes)

    def test_public_visibility_magic_link_sets_value(self):
        club = Club.objects.create(
            code="magic-club",
            name="Magic Club",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="magic@example.com",
            visible_to_public=False,
        )

        signer = TimestampSigner(salt=f"club-public-visibility:{club.code}")
        token = signer.sign("ok")

        resp = self.client.get(
            reverse("club-public-visibility", args=(club.code, token)) + "?visible=true"
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("visibility_updated=public", resp["Location"])
        club.refresh_from_db()
        self.assertTrue(club.visible_to_public)

        resp = self.client.get(
            reverse("club-public-visibility", args=(club.code, token))
            + "?visible=false"
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("visibility_updated=private", resp["Location"])
        club.refresh_from_db()
        self.assertFalse(club.visible_to_public)

        resp = self.client.get(reverse("clubs-detail", args=(club.code,)))
        self.assertEqual(resp.status_code, 404)

    def test_public_visibility_magic_link_redirects_on_errors(self):
        club = Club.objects.create(
            code="magic-club-error",
            name="Magic Club Error",
            classification=self.classification1,
            category=self.category1,
            approved=True,
            active=True,
            email="magic@example.com",
            visible_to_public=False,
        )

        signer = TimestampSigner(salt=f"club-public-visibility:{club.code}")
        token = signer.sign("ok")

        # Invalid signature
        resp = self.client.get(
            reverse("club-public-visibility", args=(club.code, token + "x"))
            + "?visible=true"
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("visibility_link=invalid", resp["Location"])

        # Missing desired value
        resp = self.client.get(
            reverse("club-public-visibility", args=(club.code, token))
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("visibility_link=missing", resp["Location"])

        # Expired token
        with patch("clubs.views.ClubPublicVisibilityMagicLinkView.max_age_seconds", 0):
            expired_token = signer.sign("ok")
            time.sleep(1)
            resp = self.client.get(
                reverse("club-public-visibility", args=(club.code, expired_token))
                + "?visible=true"
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("visibility_link=expired", resp["Location"])

    def test_club_list_bypass_includes_inactive_clubs(self):
        """
        Test that bypass=true shows inactive clubs even for regular users.
        """
        # Make club1 inactive
        self.club1.active = False
        self.club1.save()

        # Without bypass, inactive club should be hidden
        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertNotIn("test-club", codes)
        self.assertIn("wharton-council", codes)

        # With bypass=true, inactive club should be visible
        resp = self.client.get(reverse("clubs-list") + "?bypass=true")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn("test-club", codes)
        self.assertIn("wharton-council", codes)

    def test_club_list_shows_all_inactive_clubs_to_users_with_special_permissions(self):
        """
        Test that users with special permissions
        (see_pending_clubs, manage_club, approve_club) can see all inactive clubs.
        """
        # Make club1 inactive
        self.club1.active = False
        self.club1.save()

        # Give user1 the see_pending_clubs permission
        content_type = ContentType.objects.get_for_model(Club)
        permission = Permission.objects.get(
            codename="see_pending_clubs", content_type=content_type
        )
        self.user1.user_permissions.add(permission)
        self.user1.save()

        # Login as user1
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]

        # Should see inactive club
        self.assertIn("test-club", codes)
        # Should still see active clubs
        self.assertIn("wharton-council", codes)

        # Clean up
        self.user1.user_permissions.remove(permission)
        self.user1.save()
        self.club1.active = True
        self.club1.save()

    def test_club_list_active_clubs_always_visible(self):
        """
        Test that active clubs are always visible to everyone.
        This could be subject to approval filtering, so we set approved to True.
        """
        # Ensure both existing clubs are active
        self.club1.active = True
        self.club1.save()
        self.wc.active = True
        self.wc.save()

        # Test as anonymous user
        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn("test-club", codes)
        self.assertIn("wharton-council", codes)

        # Test as regular user
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(reverse("clubs-list"))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode("utf-8"))
        codes = [club["code"] for club in data]
        self.assertIn("test-club", codes)
        self.assertIn("wharton-council", codes)

    def test_club_detail_diff(self):
        """
        Test that diff returns the correct old and new club for a club in approval queue
        """

        # create club that requires approval
        new_club = Club.objects.create(
            code="new-club",
            name="New Club",
            description="We're the spirits of open source.",
            approved=None,
            active=True,
            email="example@example.com",
        )

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=new_club, role=Membership.ROLE_OFFICER
        )

        # login to officer user
        self.client.login(username=self.user4.username, password="test")

        # New club should not have any old data
        resp = self.client.get(reverse("clubs-club-detail-diff", args=(new_club.code,)))
        data = json.loads(resp.content.decode("utf-8"))

        self.assertEqual(data["new-club"]["name"]["new"], "New Club")
        self.assertEqual(data["new-club"]["name"]["old"], None)

        self.assertEqual(
            data["new-club"]["description"]["new"], "We're the spirits of open source."
        )
        self.assertEqual(data["new-club"]["description"]["old"], None)

        self.assertEqual(data["new-club"]["image"]["new"], "")
        self.assertEqual(data["new-club"]["image"]["old"], None)

        # approve club
        new_club.approved = True
        new_club.save(update_fields=["approved"])
        new_club.refresh_from_db()
        self.assertTrue(new_club.approved)

        # trigger reapproval by changing name
        resp = self.client.patch(
            reverse("clubs-detail", args=(new_club.code,)),
            {"name": "New Club 2"},
            content_type="application/json",
        )

        # Ensure change successful
        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.get(reverse("clubs-club-detail-diff", args=(new_club.code,)))
        data = json.loads(resp.content.decode("utf-8"))

        new_club.refresh_from_db()
        self.assertFalse(new_club.approved)
        self.assertEqual(data["new-club"]["name"]["new"], "New Club 2")

        # approve club
        new_club.approved = True
        new_club.save(update_fields=["approved"])
        new_club.refresh_from_db()
        self.assertTrue(new_club.approved)

        # changing description should not trigger reapproval.
        # Might later be changed back to trigger reapproval
        resp = self.client.patch(
            reverse("clubs-detail", args=(new_club.code,)),
            {"description": "We are open source, expect us."},
            content_type="application/json",
        )

        # Ensure change successful
        self.assertIn(resp.status_code, [200, 201], resp.content)
        new_club.refresh_from_db()
        self.assertTrue(new_club.approved)

        resp = self.client.get(reverse("clubs-club-detail-diff", args=(new_club.code,)))
        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(
            data["new-club"],
            "No changes that require approval made since last approval",
        )

        # change club name twice before approval
        resp = self.client.patch(
            reverse("clubs-detail", args=(new_club.code,)),
            {"name": "New Club 3"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        resp = self.client.patch(
            reverse("clubs-detail", args=(new_club.code,)),
            {"name": "New Club 4"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # Ensure club is marked as not approved
        new_club.refresh_from_db()
        self.assertFalse(new_club.approved)

        resp = self.client.get(reverse("clubs-club-detail-diff", args=(new_club.code,)))
        data = json.loads(resp.content.decode("utf-8"))

        # should have latest unapproved name
        self.assertEqual(
            data["new-club"]["name"]["new"],
            "New Club 4",
        )
        # should have latest approved name
        self.assertEqual(
            data["new-club"]["name"]["old"],
            "New Club 2",
        )
        # should have latest description, since description doesn't require reapproval
        self.assertEqual(
            data["new-club"]["description"]["new"],
            "We are open source, expect us.",
        )
        # should have latest description
        self.assertEqual(
            data["new-club"]["description"]["old"],
            "We are open source, expect us.",
        )
        # difference will just return current description
        self.assertEqual(
            data["new-club"]["description"]["diff"],
            "We are open source, expect us.",
        )

        resp = self.client.patch(
            reverse("clubs-detail", args=(new_club.code,)),
            {"description": "We are not open, do not expect us."},
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)

        resp = self.client.get(reverse("clubs-club-detail-diff", args=(new_club.code,)))
        data = json.loads(resp.content.decode("utf-8"))

        self.assertEqual(
            # the edit time changes every run, so leave it out
            re.sub(
                r' data-edited="[^"]*"', "", data["new-club"]["description"]["diff"]
            ),
            """We are <ins data-editor="Benedict Arnold" style="text-decoration: no"""
            """ne; background-color: #dafdd5; opacity: 1;">not</ins> open<del data"""
            """-editor="Benedict Arnold" style="text-decoration: none; background-"""
            """color: #ffbdbd; opacity: 0.8;"> source</del>, <ins data-editor="Ben"""
            """edict Arnold" style="text-decoration: none; background-color: #dafd"""
            """d5; opacity: 1;">do not</ins> expect us.""",
        )

        # attempt to get diff of approved club
        new_club.approved = True
        new_club.save(update_fields=["approved"])
        new_club.refresh_from_db()
        self.assertTrue(new_club.approved)
        resp3 = self.client.get(
            reverse("clubs-club-detail-diff", args=(new_club.code,))
        )
        new_data1 = json.loads(resp3.content.decode("utf-8"))
        self.assertEqual(
            new_data1["new-club"],
            "No changes that require approval made since last approval",
        )

    def test_club_modify_wrong_auth(self):
        """
        Outsiders should not be able to modify a club.
        """
        self.client.login(username=self.user4.username, password="test")
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"description": "We do stuff.", "tags": []},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_modify_insufficient_auth(self):
        """
        Ordinary members should not be able to modify the club.
        """
        Membership.objects.create(
            club=Club.objects.get(code=self.club1.code), person=self.user2
        )
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"description": "We do stuff.", "tags": []},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_retrieve(self):
        """
        Ordinary members should be able to retrieve the club.
        """
        Membership.objects.create(
            club=Club.objects.get(code=self.club1.code), person=self.user2
        )
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200], resp.content)

    def test_club_children(self):
        """
        Any user should be able to view clubs children tree.
        """
        self.client.login(username=self.user3.username, password="test")
        resp = self.client.get(reverse("clubs-children", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200], resp.content)

    def test_club_modify(self):
        """
        Owners and officers should be able to modify the club.
        """
        tag3 = Tag.objects.create(name="College")

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user1.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {
                "description": "We do stuff.",
                "tags": [{"name": tag3.name}, {"name": "Graduate"}],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure that changes were made
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200], resp.content)

        data = json.loads(resp.content.decode("utf-8"))
        self.assertEqual(data["description"], "We do stuff.")
        self.assertEqual(len(data["tags"]), 2)

    def test_club_modify_child(self):
        """
        Officers of parent clubs should be able to modify child clubs
        (e.g. clubs with the parent badge).
        """
        child_club = Club.objects.create(
            name="WC Member Club",
            code="wc-club",
            description="We love Wharton",
        )
        Membership.objects.create(
            person=self.user4, club=self.wc, role=Membership.ROLE_OFFICER
        )

        self.client.login(username=self.user4.username, password="test")

        # assert that we can't modify a non-child club
        resp = self.client.patch(
            reverse("clubs-detail", args=(child_club.code,)),
            {"description": "We hate Wharton"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

        # assert that we can modify a child club
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("badge-clubs-list", args=(self.wc_badge.id,)),
            {"club": child_club.code},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        child_club.refresh_from_db()
        self.assertEqual(child_club.badges.count(), 1)
        self.assertEqual(child_club.badges.all()[0], self.wc_badge)
        self.assertEqual(child_club.parent_orgs.count(), 1)
        self.assertEqual(child_club.parent_orgs.all()[0], self.wc)

        self.client.login(username=self.user4.username, password="test")
        resp = self.client.patch(
            reverse("clubs-detail", args=(child_club.code,)),
            {"description": "We hate Wharton"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # assert that removing the badge also removes the parent relationship
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.delete(
            reverse("badge-clubs-detail", args=(self.wc_badge.id, child_club.code)),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        child_club.refresh_from_db()
        self.assertEqual(child_club.badges.count(), 0)
        self.assertEqual(child_club.parent_orgs.count(), 0)

        # assert that we can no longer modify the club after badge removal
        self.client.login(username=self.user4.username, password="test")
        resp = self.client.patch(
            reverse("clubs-detail", args=(child_club.code,)),
            {"description": "We love Wharton again"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_archive_no_auth(self):
        """
        Unauthenticated users should not be able to archive a club.
        """
        resp = self.client.delete(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_archive(self):
        """
        Owners should be able to archive the club.
        """
        Membership.objects.create(
            club=self.club1, person=self.user1, role=Membership.ROLE_OWNER
        )
        self.client.login(username=self.user1.username, password="test")

        # archive club
        resp = self.client.delete(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200, 204], resp.content)

        # ensure archived was correctly recorded
        club = Club.objects.filter(archived=True).first()
        self.assertTrue(club is not None)
        self.assertEqual(club.code, self.club1.code)
        self.assertTrue(club.archived)
        self.assertEqual(club.archived_by, self.user1)

        # ensure club was taken off clubs endpoint
        resp = self.client.get(reverse("clubs-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        codes = [club["code"] for club in resp.data]
        self.assertNotIn(self.club1.code, codes)

        # unarchive club
        self.club1.archived = False
        self.club1.archived_by = None
        self.club1.archived_on = None
        self.club1.save()

        # ensure club was put back on clubs endpoint
        cache.clear()
        resp = self.client.get(reverse("clubs-list"))
        self.assertIn(resp.status_code, [200], resp.content)
        codes = [club["code"] for club in resp.data]
        self.assertIn(self.club1.code, codes)

    def test_manage_club_does_not_imply_delete_club(self):
        manage_club = Permission.objects.get(
            codename="manage_club", content_type__app_label="clubs"
        )
        delete_club = Permission.objects.get(
            codename="delete_club", content_type__app_label="clubs"
        )
        self.user2.user_permissions.add(manage_club)
        self.client.login(username=self.user2.username, password="test")

        resp = self.client.delete(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertEqual(resp.status_code, 403, resp.content)

        self.user2.user_permissions.add(delete_club)
        resp = self.client.delete(reverse("clubs-detail", args=(self.club1.code,)))
        self.assertEqual(resp.status_code, 204, resp.content)

    def test_club_deactivate(self):
        """
        Owners should be able to deactivate the club.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"active": False},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        # ensure club was deactivated
        self.assertFalse(Club.objects.get(name="Test Club").active)

    def test_club_deactivate_insufficient_auth(self):
        """
        Officers should not be able to deactivate the club.
        """
        Membership.objects.create(
            club=self.club1, person=self.user2, role=Membership.ROLE_MEMBER
        )
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"active": False},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_global_manager_can_renew_without_local_membership(self):
        self.club1.active = False
        self.club1.constitution = Asset.objects.create(
            name="test-club.pdf",
            club=self.club1,
            file=self.constitution_upload("test-club.pdf"),
        )
        self.club1.save(update_fields=["active", "constitution"])
        self.user2.user_permissions.add(
            Permission.objects.get(
                codename="manage_club", content_type__app_label="clubs"
            )
        )
        self.client.login(username=self.user2.username, password="test")

        resp = self.client.patch(
            reverse("clubs-detail", args=(self.club1.code,)),
            {"active": True},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        self.club1.refresh_from_db()
        self.assertTrue(self.club1.active)

    def test_club_bypass_for_invite(self):
        """
        Test the bypass feature for retrieving a single club that is inactive.
        This is required in order for the invitation page to work correctly.
        """
        # ensure that this all works without an active club
        self.club1.active = False
        self.club1.approved = None
        self.club1.save()

        # login to a non superuser
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        resp = self.client.get(
            reverse("clubs-detail", args=(self.club1.code,)) + "?bypass=true"
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertIn("code", resp.data)

    def test_club_invite(self):
        """
        Test the email invitation feature.
        """
        # ensure that this all works without an active club
        self.club1.active = False
        self.club1.approved = None
        self.club1.save()

        # login to a superuser
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("club-invite", args=(self.club1.code,)),
            {
                "emails": "one@pennlabs.org, two@pennlabs.org, three@pennlabs.org",
                "role": Membership.ROLE_OFFICER,
                "title": "Member",
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        data = json.loads(resp.content.decode("utf-8"))

        # ensure membership invite was created
        invites = MembershipInvite.objects.filter(club__code=self.club1.code)
        self.assertEqual(invites.count(), 3, data)
        self.assertEqual(
            list(invites.values_list("role", flat=True)),
            [Membership.ROLE_OFFICER] * 3,
            data,
        )
        self.assertEqual(len(mail.outbox), 3, mail.outbox)

        # ensure we can get all memberships
        ids_and_tokens = MembershipInvite.objects.filter(
            club__code=self.club1.code
        ).values_list("id", "token")
        for id, token in ids_and_tokens:
            resp = self.client.get(
                reverse("club-invites-detail", args=(self.club1.code, id))
            )
            self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure invite can be redeemed
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.patch(
            reverse(
                "club-invites-detail", args=(self.club1.code, ids_and_tokens[0][0])
            ),
            {"token": ids_and_tokens[0][1], "public": True},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        flt = Membership.objects.filter(club=self.club1, person=self.user5)
        self.assertTrue(flt.exists())
        self.assertTrue(flt.first().public)

        # ensure invite cannot be reclaimed
        resp = self.client.patch(
            reverse(
                "club-invites-detail", args=(self.club1.code, ids_and_tokens[0][0])
            ),
            {"token": ids_and_tokens[0][1]},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403, 404], resp.content)

        # ensure invite can be deleted
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.delete(
            reverse("club-invites-detail", args=(self.club1.code, ids_and_tokens[1][0]))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        # ensure a second invite can be claimed without toggling on public status
        # when user is not a superuser
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        # ensure fetching invite information works
        resp = self.client.get(
            reverse("club-invites-detail", args=(self.club1.code, ids_and_tokens[2][0]))
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertIn("id", resp.data)

        # ensure redeeming invite works
        resp = self.client.patch(
            reverse(
                "club-invites-detail", args=(self.club1.code, ids_and_tokens[2][0])
            ),
            {"token": ids_and_tokens[2][1], "public": False},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        flt = Membership.objects.filter(club=self.club1, person=self.user4)
        self.assertTrue(flt.exists())
        self.assertFalse(flt.first().public)

    def test_club_invite_email_check(self):
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("club-invite", args=(self.club1.code,)),
            {
                "emails": "test@example.upenn.edu",
                "role": Membership.ROLE_OFFICER,
                "title": "Member",
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        invite = MembershipInvite.objects.filter(club__code=self.club1.code).first()

        self.client.login(username=self.user1.username, password="test")

        resp = self.client.patch(
            reverse("club-invites-detail", args=(self.club1.code, invite.id)),
            {"token": invite.token},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        self.assertTrue(len(mail.outbox), 2)

    def test_club_invite_email_resend(self):
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("club-invite", args=(self.club1.code,)),
            {
                "emails": "test@example.upenn.edu",
                "role": Membership.ROLE_MEMBER,
                "title": "Member",
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        invite = MembershipInvite.objects.filter(club__code=self.club1.code).first()

        resp = self.client.put(
            reverse("club-invites-resend", args=(self.club1.code, invite.id)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

    def test_send_invite_with_acceptance_email(self):
        # sending application emails is an officer-only action
        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OFFICER
        )
        self.client.login(username=self.user1.username, password="test")

        # Create a club application
        now = timezone.now()
        application = ClubApplication.objects.create(
            name="Ordinary Name",
            club=self.club1,
            application_start_time=now,
            application_end_time=now + timezone.timedelta(days=1),
            result_release_time=now + timezone.timedelta(days=2),
            is_wharton_council=False,
        )
        application.save()

        applicants = [self.user1, self.user2, self.user3, self.user4, self.user5]
        statuses = [
            ApplicationSubmission.ACCEPTED,
            ApplicationSubmission.ACCEPTED,
            ApplicationSubmission.REJECTED_AFTER_INTERVIEW,
            ApplicationSubmission.REJECTED_AFTER_WRITTEN,
            ApplicationSubmission.PENDING,
        ]

        # Create submissions for each applicant
        ApplicationSubmission.objects.bulk_create(
            [
                ApplicationSubmission(
                    user=applicant,
                    application=application,
                    committee=None,
                    status=status,
                    reason="a reason",
                )
                for applicant, status in zip(applicants, statuses)
            ]
        )

        # Send acceptance & invitation emails
        resp = self.client.post(
            reverse(
                "club-applications-send-emails",
                kwargs={"club_code": self.club1.code, "pk": application.pk},
            ),
            {
                "allow_resend": True,
                "dry_run": False,
                "email_type": {"id": "acceptance", "name": "Acceptance"},
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # Check that invitations were created
        invite1 = MembershipInvite.objects.filter(
            club=application.club, email=self.user1.email
        ).first()
        invite2 = MembershipInvite.objects.filter(
            club=application.club, email=self.user2.email
        ).first()
        self.assertIsNotNone(invite1)
        self.assertIsNotNone(invite2)

        expiry_date = now + timezone.timedelta(days=5)

        # Compare the expiry dates excluding microseconds
        self.assertLessEqual(
            abs(invite1.expires_at - expiry_date), timezone.timedelta(minutes=5)
        )

        self.assertLessEqual(
            abs(invite2.expires_at - expiry_date), timezone.timedelta(minutes=5)
        )

        # Check that applicants not accepted are not invited
        self.assertFalse(
            MembershipInvite.objects.filter(
                club=application.club, email=self.user3.email
            ).exists()
        )
        self.assertFalse(
            MembershipInvite.objects.filter(
                club=application.club, email=self.user4.email
            ).exists()
        )
        self.assertFalse(
            MembershipInvite.objects.filter(
                club=application.club, email=self.user5.email
            ).exists()
        )

    def test_club_application_duplicate_committees(self):
        """
        Test that duplicate committees are not allowed
        """
        self.client.login(username=self.user5.username, password="test")

        # Creating new application with duplicate committees
        resp = self.client.post(
            reverse("club-applications-list", args=(self.club1.code,)),
            data={
                "name": "Test Application",
                "application_start_time": timezone.now() + timezone.timedelta(days=1),
                "application_end_time": timezone.now() + timezone.timedelta(days=2),
                "result_release_time": timezone.now() + timezone.timedelta(days=3),
                "committees": [{"name": "Committee 1"}, {"name": "Committee 1"}],
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Committee names must be unique", str(resp.content))

        # Patching existing application with duplicate committees
        application = ClubApplication.objects.create(
            name="Test Application",
            club=self.club1,
            application_start_time=timezone.now() + timezone.timedelta(days=1),
            application_end_time=timezone.now() + timezone.timedelta(days=2),
            result_release_time=timezone.now() + timezone.timedelta(days=3),
            is_wharton_council=False,
        )

        resp = self.client.patch(
            reverse("club-applications-detail", args=(self.club1.code, application.id)),
            {"committees": [{"name": "Committee 1"}, {"name": "Committee 1"}]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Committee names must be unique", str(resp.content))

    def test_club_applications_can_be_ordered_by_cycle_then_creation_time(self):
        now = timezone.now()
        previous_cycle = ClubApplication.objects.create(
            name="Previous Cycle",
            club=self.club1,
            application_start_time=now + timezone.timedelta(days=1),
            application_end_time=now + timezone.timedelta(days=2),
            result_release_time=now + timezone.timedelta(days=3),
        )
        earlier_created = ClubApplication.objects.create(
            name="Earlier Created",
            club=self.club1,
            application_start_time=now + timezone.timedelta(days=10),
            application_end_time=now + timezone.timedelta(days=11),
            result_release_time=now + timezone.timedelta(days=12),
        )
        later_created = ClubApplication.objects.create(
            name="Later Created",
            club=self.club1,
            application_start_time=earlier_created.application_start_time,
            application_end_time=now + timezone.timedelta(days=11),
            result_release_time=now + timezone.timedelta(days=12),
        )
        ClubApplication.objects.filter(pk=earlier_created.pk).update(
            created_at=now - timezone.timedelta(days=1)
        )

        resp = self.client.get(
            reverse("club-applications-list", args=(self.club1.code,)),
            {"ordering": "-application_start_time,-created_at,-id"},
        )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            [item["id"] for item in resp.json()],
            [later_created.id, earlier_created.id, previous_cycle.id],
        )

    def test_club_invite_insufficient_auth(self):
        self.client.login(username=self.user2.username, password="test")
        Membership.objects.create(person=self.user2, club=self.club1)

        resp = self.client.post(
            reverse("club-invite", args=(self.club1.code,)),
            {"emails": "one@pennlabs.org, two@pennlabs.org, three@pennlabs.org"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_invite_insufficient_permissions(self):
        self.client.login(username=self.user2.username, password="test")
        Membership.objects.create(
            person=self.user2, club=self.club1, role=Membership.ROLE_OFFICER
        )

        resp = self.client.post(
            reverse("club-invite", args=(self.club1.code,)),
            {
                "emails": "one@pennlabs.org, two@pennlabs.org, three@pennlabs.org",
                "role": Membership.ROLE_OWNER,
                "title": "Supreme Leader",
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_has_badges(self):
        badge = Badge(label="SAC Funded", description="", visible=True)
        badge.save()
        self.club1.badges.add(badge)
        resp = self.client.get(reverse("clubs-detail", args=(self.club1.code,)))
        club = json.loads(resp.content)
        badge_json = club["badges"][0]
        self.assertEqual(badge.label, badge_json["label"])

    def test_create_note(self):
        self.client.login(username=self.user2.username, password="test")

        # Try to create note without permissions
        resp = self.client.post(
            reverse("clubs-detail", args=(self.club1.code,)) + "notes/",
            {
                "creator": self.user2.username,
                "creating_club": self.club1.code,
                "subject_club": self.club1.code,
                "title": "Note1",
                "content": "Content",
                "creating_club_permission": 20,
                "outside_club_permission": 0,
            },
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [400, 403], resp.content)

        Membership.objects.create(
            person=self.user2, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # Creating note after given permissions
        resp = self.client.post(
            reverse("clubs-detail", args=(self.club1.code,)) + "notes/",
            {
                "creator": self.user2.username,
                "creating_club": self.club1.code,
                "subject_club": self.club1.code,
                "title": "Note1",
                "content": "Content",
                "creating_club_permission": 20,
                "outside_club_permission": 0,
            },
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [200, 201], resp.content)

        # Still cannot create note above permission level
        resp = self.client.post(
            reverse("clubs-detail", args=(self.club1.code,)) + "notes/",
            {
                "creator": self.user2.username,
                "creating_club": self.club1.code,
                "subject_club": self.club1.code,
                "title": "Note1",
                "content": "Content",
                "creating_club_permission": 0,
                "outside_club_permission": 0,
            },
            content_type="application/json",
        )

        self.assertIn(resp.status_code, [400, 403], resp.content)

    def test_club_report_selects_one_field(self):
        res = self.client.get(
            reverse("clubs-list"), {"format": "xlsx", "fields": "name"}
        )
        self.assertEqual(200, res.status_code)
        self.assertEqual(self.NUM_CLUBS, len(res.data))
        self.assertTrue(isinstance(res.data[0], dict))
        self.assertEqual(1, len(res.data[0]))

    def test_club_report_selects_few_fields(self):
        res = self.client.get(
            reverse("clubs-list"), {"format": "xlsx", "fields": "name,code"}
        )
        self.assertEqual(200, res.status_code)
        self.assertEqual(self.NUM_CLUBS, len(res.data))
        self.assertTrue(isinstance(res.data[0], dict))
        self.assertEqual(2, len(res.data[0]))

    def test_club_report_selects_all_fields(self):
        res = self.client.get(reverse("clubs-list"), {"format": "xlsx"})
        self.assertEqual(200, res.status_code)
        self.assertEqual(self.NUM_CLUBS, len(res.data))
        self.assertTrue(isinstance(res.data[0], dict))
        self.assertTrue(len(res.data[0]) > 2)

    def test_club_members_report(self):
        # login for extended member information
        self.client.login(username=self.user5.username, password="test")

        # add a membership
        Membership.objects.create(person=self.user5, club=self.club1)

        # generate the report
        resp = self.client.get(
            reverse("club-members-list", args=("test-club",)), {"format": "xlsx"}
        )
        self.assertEqual(200, resp.status_code)
        self.assertEqual(1, len(resp.data))

    def test_club_subscriptions_report(self):
        resp = self.client.get(
            reverse("clubs-subscription", args=("test-club",)), {"format": "xlsx"}
        )
        self.assertEqual(200, resp.status_code)

    def test_club_questions(self):
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        self.assertEqual(200, resp.status_code)

        # ensure only approved questions are shown
        self.assertEqual(1, len(resp.data))

    def test_club_question_answer(self):
        # add officer to club
        Membership.objects.create(
            person=self.user5, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # login to an account
        self.client.login(username=self.user4.username, password="test")

        # fetch question list from server
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        self.assertEqual(200, resp.status_code)
        old_count = len(resp.data)

        # generate a question
        resp = self.client.post(
            reverse("club-questions-list", args=("test-club",)),
            {"question": "Is this club cool?", "is_anonymous": False},
        )
        question_id = json.loads(resp.content.decode("utf-8"))["id"]
        self.assertIn(resp.status_code, [200, 201])

        # fetch question list from server
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        self.assertEqual(200, resp.status_code)

        # ensure question appears in response
        self.assertEqual(len(resp.data), old_count + 1, resp.data)

        # ensure email was sent out notifying officer of question
        self.assertEqual(len(mail.outbox), 1, mail.outbox)

        # ensure that unliking a question answer that is not yet liked does nothing
        resp = self.client.post(
            reverse(
                "club-questions-unlike",
                args=(
                    "test-club",
                    question_id,
                ),
            )
        )
        self.assertEqual(200, resp.status_code)
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        data = json.loads(resp.content.decode("utf-8"))
        for question in data:
            self.assertEqual(0, question["likes"])

        # test if question answer was liked successfully
        resp = self.client.post(
            reverse(
                "club-questions-like",
                args=(
                    "test-club",
                    question_id,
                ),
            )
        )
        self.assertEqual(200, resp.status_code)
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        data = json.loads(resp.content.decode("utf-8"))
        for question in data:
            if question["id"] == question_id:
                self.assertEqual(1, question["likes"])
                self.assertTrue(question["user_liked"])
            else:
                self.assertEqual(0, question["likes"])

        # ensures liking a question answer twice does not increase the number of likes
        resp = self.client.post(
            reverse(
                "club-questions-like",
                args=(
                    "test-club",
                    question_id,
                ),
            )
        )
        self.assertEqual(200, resp.status_code)
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        data = json.loads(resp.content.decode("utf-8"))
        for question in data:
            if question["id"] == question_id:
                self.assertEqual(1, question["likes"])

        # check if question answer was unliked successfully
        resp = self.client.post(
            reverse(
                "club-questions-unlike",
                args=(
                    "test-club",
                    question_id,
                ),
            )
        )
        self.assertEqual(200, resp.status_code)
        resp = self.client.get(reverse("club-questions-list", args=("test-club",)))
        data = json.loads(resp.content.decode("utf-8"))
        for question in data:
            self.assertEqual(0, question["likes"])

    def test_club_sensitive_field_renew(self):
        """
        When editing sensitive fields like the name, description, and club image,
        require the club to be reapproved.
        """
        club = self.club1

        # ensure club is approved
        self.assertTrue(club.approved)

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=club, role=Membership.ROLE_OFFICER
        )

        # login to officer user
        self.client.login(username=self.user4.username, password="test")

        # Close reapproval queue
        queue_settings = RegistrationQueueSettings.get()
        queue_settings.reapproval_queue_open = False
        queue_settings.save()

        for field in {"name"}:
            # edit sensitive field
            resp = self.client.patch(
                reverse("clubs-detail", args=(club.code,)),
                {field: "New Club Name/Description"},
                content_type="application/json",
            )
            self.assertIn(resp.status_code, [400], resp.content)

            # ensure club is marked as approved (request didn't go through)
            club.refresh_from_db()
            self.assertTrue(club.approved)

        # ensure that explicit reapproval requests without sensitive fields are
        # still not allowed
        club.approved = False
        club.save(update_fields=["approved"])
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"approved": None},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [400], resp.content)
        club.approved = True
        club.save(update_fields=["approved"])

        # ensure that non-reapproval requests are still allowed
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"address": "1234 Walnut St."},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        # Re-open reapproval queue
        queue_settings.reapproval_queue_open = True
        queue_settings.save()

        # store result of approval history query
        resp = self.client.get(reverse("clubs-history", args=(club.code,)))
        self.assertIn(resp.status_code, [200], resp.content)
        previous_history = json.loads(resp.content.decode("utf-8"))
        self.assertTrue(previous_history[0]["approved"])

        for field in {"name"}:
            # edit sensitive field
            resp = self.client.patch(
                reverse("clubs-detail", args=(club.code,)),
                {field: "New Club Name/Description"},
                content_type="application/json",
            )
            self.assertIn(resp.status_code, [200, 201], resp.content)
            resp = self.client.get(reverse("clubs-history", args=(club.code,)))
            # find the approval history
            resp = self.client.get(reverse("clubs-history", args=(club.code,)))
            self.assertIn(resp.status_code, [200], resp.content)
            history = json.loads(resp.content.decode("utf-8"))
            self.assertEqual(len(history), len(previous_history) + 1)
            self.assertFalse(history[0]["approved"])

            # ensure club is marked as not approved
            club.refresh_from_db()
            self.assertFalse(club.approved)

            # reset to approved
            club.approved = True
            club.save(update_fields=["approved"])

        # login to superuser account
        self.client.login(username=self.user5.username, password="test")

        # ensure editing works with skipping approval
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {field: "New Club Name/Description #2"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure club is still marked as approved
        club.refresh_from_db()
        self.assertTrue(club.approved)

    def test_sensitive_field_edit_queue_closed_superuser_allowed(self):
        club = self.club1
        self.assertTrue(club.approved)

        self.client.login(username=self.user5.username, password="test")

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.reapproval_queue_open = False
        queue_settings.save()

        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"name": "Superuser Rename"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        club.refresh_from_db()
        self.assertEqual(club.name, "Superuser Rename")
        self.assertTrue(club.approved)

    def test_sensitive_field_edit_queue_closed_with_approve_permission(self):
        club = self.club1
        self.assertTrue(club.approved)

        Membership.objects.create(
            person=self.user4, club=club, role=Membership.ROLE_OFFICER
        )
        content_type = ContentType.objects.get_for_model(Club)
        perm = Permission.objects.get(
            codename="approve_club", content_type=content_type
        )
        self.user4.user_permissions.add(perm)

        self.client.login(username=self.user4.username, password="test")

        queue_settings = RegistrationQueueSettings.get()
        queue_settings.reapproval_queue_open = False
        queue_settings.save()

        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"name": "Approver Rename"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        club.refresh_from_db()
        self.assertEqual(club.name, "Approver Rename")
        self.assertTrue(club.approved)

    def test_club_detail_endpoints_unauth(self):
        """
        Ensure that club based endpoints are not usable by unauthenticated users.
        """
        club = self.club1

        # subscription endpoint should fail
        resp = self.client.get(
            reverse("clubs-subscription", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # membership requests should fail
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # uploading image should fail
        resp = self.client.post(
            reverse("clubs-upload", args=(club.code,)), content_type="application/json"
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # uploading file should fail
        resp = self.client.post(
            reverse("clubs-upload-file", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

    def test_club_detail_endpoints_insufficient_auth(self):
        """
        Ensure that the club based endpoints are not usable by users with
        insufficient auth.
        """
        # login to account
        self.client.login(username=self.user4.username, password="test")

        club = self.club1

        # ensure account is not a member
        self.assertFalse(club.membership_set.filter(person=self.user4).exists())

        # subscription endpoint should fail
        resp = self.client.get(
            reverse("clubs-subscription", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # membership requests should fail
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # uploading image should fail
        resp = self.client.post(
            reverse("clubs-upload", args=(club.code,)), content_type="application/json"
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

        # uploading file should fail
        resp = self.client.post(
            reverse("clubs-upload-file", args=(club.code,)),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

    def test_club_renew(self):
        # run deactivate script
        with open(os.devnull, "w") as f:
            call_command("deactivate", "--force", stdout=f)

        # count already sent emails
        mail_count = len(mail.outbox)

        # choose a club
        club = self.club1

        # add a badge to the club
        badge = Badge.objects.create(
            label="Test Badge", description="This is a test badge!"
        )
        club.badges.add(badge)

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=club, role=Membership.ROLE_OFFICER
        )

        # login to officer account
        self.client.login(username=self.user4.username, password="test")

        # renewing without a new constitution should fail
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"active": True},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("constitution", resp.json())
        self.assertEqual(len(mail.outbox), mail_count, mail.outbox)
        club.refresh_from_db()
        self.assertFalse(club.active)

        # mark the club as active with a new constitution (student side renewal)
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            encode_multipart(
                BOUNDARY,
                {
                    "active": "true",
                    "constitution": self.constitution_upload("renewal.pdf"),
                },
            ),
            content_type=MULTIPART_CONTENT,
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        club.refresh_from_db()
        self.assertIsNotNone(club.constitution_id)
        self.assertEqual(club.constitution.name, "renewal.pdf")

        # ensure a confirmation email was sent
        self.assertEqual(len(mail.outbox), mail_count + 1, mail.outbox)

        # renewing again can omit required fields already present on the instance
        club.active = False
        club.save(update_fields=["active"])
        existing_constitution_id = club.constitution_id
        mail_count = len(mail.outbox)

        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"active": True},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        club.refresh_from_db()
        self.assertTrue(club.active)
        self.assertEqual(club.constitution_id, existing_constitution_id)

        # Renewal still requires category and classification on the existing club.
        club_missing_required_fields = Club.objects.create(
            code="missing-required-fields-club",
            name="Missing Required Fields Club",
            active=False,
            approved=None,
        )
        club_missing_required_fields.constitution = Asset.objects.create(
            name="missing-required-fields-club.pdf",
            club=club_missing_required_fields,
            file=self.constitution_upload("missing-required-fields-club.pdf"),
        )
        club_missing_required_fields.save(update_fields=["constitution"])
        Membership.objects.create(
            person=self.user4,
            club=club_missing_required_fields,
            role=Membership.ROLE_OFFICER,
        )

        resp = self.client.patch(
            reverse(
                "clubs-detail",
                args=(club_missing_required_fields.code,),
            ),
            {"active": True},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        errors = resp.json()
        self.assertIn("category", errors)
        self.assertIn("classification", errors)
        self.assertNotIn("constitution", errors)
        club_missing_required_fields.refresh_from_db()
        self.assertFalse(club_missing_required_fields.active)

        # reinit the count
        mail_count = len(mail.outbox)

        # add approve privileges to account
        content_type = ContentType.objects.get_for_model(Club)
        self.user3.user_permissions.add(
            Permission.objects.get(codename="approve_club", content_type=content_type)
        )
        self.user3.user_permissions.add(
            Permission.objects.get(
                codename="see_pending_clubs", content_type=content_type
            )
        )

        # ensure user is not superuser
        self.assertFalse(self.user3.is_superuser)

        # login to account with approve club privilege
        self.client.login(username=self.user3.username, password="test")

        # approve the club
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"approved": True, "approved_comment": "This is a great club!"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure email is sent out to let club know
        self.assertEqual(len(mail.outbox), mail_count + 1, mail.outbox)

        # update mail count
        mail_count = len(mail.outbox)

        # mark club has unapproved
        club.approved = None
        club.save(update_fields=["approved"])

        # reject the club
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"approved": False, "approved_comment": "This is a bad club!"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure email is sent out to let club know
        self.assertEqual(len(mail.outbox), mail_count + 1, mail.outbox)

        # approve the club without comment
        club.approved = None
        club.save(update_fields=["approved"])

        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"approved": True, "approved_comment": ""},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure badge still exists
        self.assertTrue(club.badges.filter(pk=badge.pk).count(), 1)

        # mark club as unapproved
        club.approved = None
        club.save(update_fields=["approved"])

        # login as user without approve permissions
        self.assertFalse(self.user2.has_perm("clubs.approve_club"))
        Membership.objects.create(
            person=self.user2, club=club, role=Membership.ROLE_OFFICER
        )

        self.client.login(username=self.user2.username, password="test")

        # try approving the club
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"approved": True, "approved_comment": "I'm approving my own club!"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [401, 403], resp.content)

    def test_club_analytics(self):
        # choose a club
        club = self.club1

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=club, role=Membership.ROLE_OFFICER
        )

        # login to officer account
        self.client.login(username=self.user4.username, password="test")

        # hit analytics endpoint
        resp = self.client.get(reverse("clubs-analytics", args=(club.code,)))
        self.assertIn(resp.status_code, [200], resp.content)

    def test_report_saving(self):
        # login as superuser
        self.client.login(username=self.user5.username, password="test")
        self.assertTrue(self.user5.is_superuser)

        # fetch reports
        resp = self.client.get(reverse("reports-list"))
        self.assertIn(resp.status_code, [200], resp.content)

        name = "Test Report 123"

        # add new report twice
        for i in range(2):
            resp = self.client.post(
                reverse("reports-list"),
                {
                    "name": name,
                    "description": "This is a test report!",
                    "parameters": json.dumps({"format": "xlsx", "fields": "code,name"}),
                    "public": False,
                },
            )
            self.assertIn(resp.status_code, [200, 201], resp.content)

        # ensure only one version of report exists at end
        resp = self.client.get(reverse("reports-list"))
        self.assertIn(resp.status_code, [200], resp.content)

        data = resp.json()
        report_names = [rep["name"] for rep in data if rep["name"] == name]
        self.assertEqual(report_names, [name])

    def test_list_options(self):
        # test normal operating conditions
        resp = self.client.get(reverse("options"))
        self.assertIn(resp.status_code, [200], resp.content)

        # test with club fair
        now = timezone.now()
        fair = ClubFair.objects.create(
            name="SAC Fair",
            start_time=now - datetime.timedelta(days=1),
            end_time=now + datetime.timedelta(days=1),
            registration_end_time=now - datetime.timedelta(weeks=1),
        )

        resp = self.client.get(reverse("options"))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertTrue(resp.data["FAIR_OPEN"])
        self.assertFalse(resp.data["PRE_FAIR"])

        # test pre fair status
        fair.start_time = now + datetime.timedelta(days=2)
        fair.end_time = now + datetime.timedelta(days=3)
        fair.save()

        resp = self.client.get(reverse("options"))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertTrue(resp.data["PRE_FAIR"])
        self.assertFalse(resp.data["FAIR_OPEN"])

    def test_club_fair_registration(self):
        # create a fair
        now = timezone.now()
        fair = ClubFair.objects.create(
            name="SAC Fair",
            organization="Student Activities Council",
            start_time=now + datetime.timedelta(days=7),
            end_time=now + datetime.timedelta(days=14),
            registration_start_time=now - datetime.timedelta(days=1),
            registration_end_time=now + datetime.timedelta(days=1),
            virtual=True,
            questions=json.dumps(
                [
                    {
                        "name": "fav_color",
                        "label": "What is your favorite color?",
                        "type": "radio",
                        "choices": [
                            {"id": "red", "label": "Red"},
                            {"id": "blue", "label": "Blue"},
                        ],
                    }
                ]
            ),
        )

        # add the SAC badge to the club
        badge, _ = Badge.objects.get_or_create(label="SAC")
        self.club1.badges.add(badge)

        # legacy assets no longer satisfy the constitution requirement
        Asset.objects.create(
            name="constitution.pdf",
            club=self.club1,
            file=self.constitution_upload(),
        )

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # login to officer account
        self.client.login(username=self.user4.username, password="test")

        # registering for the fair should fail without Club.constitution
        resp = self.client.post(
            reverse("clubfairs-register", args=(fair.id,)),
            {"status": True, "club": self.club1.code, "answers": ["red"]},
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertFalse(resp.data["success"], resp.content)
        self.assertFalse(
            ClubFairRegistration.objects.filter(club=self.club1, fair=fair).exists()
        )

        self.club1.constitution = Asset.objects.create(
            name="test-club.pdf",
            club=self.club1,
            file=self.constitution_upload("test-club.pdf"),
        )
        self.club1.save(update_fields=["constitution"])

        # register for the fair
        resp = self.client.post(
            reverse("clubfairs-register", args=(fair.id,)),
            {"status": True, "club": self.club1.code, "answers": ["red"]},
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertTrue(resp.data["success"], resp.content)

        # ensure registration was processed
        self.assertTrue(
            ClubFairRegistration.objects.filter(club=self.club1, fair=fair).exists()
        )

    def test_bulk_edit(self):
        """
        Test the club bulk editing endpoint.
        """
        # login to superuser account
        self.client.login(username=self.user5.username, password="test")

        # perform bulk add
        tag = Tag.objects.create(name="Bulk Tag")
        tag2 = Tag.objects.create(name="Bulk Tag #2")

        resp = self.client.post(
            reverse("clubs-bulk"),
            {
                "action": "add",
                "clubs": "\n".join(Club.objects.values_list("code", flat=True)),
                "tags": [{"id": tag.id}, {"id": tag2.id}],
            },
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertTrue("success" in resp.data, resp.content)

        # enure tags were added
        self.assertEqual(tag.club_set.count(), Club.objects.count())
        self.assertEqual(tag2.club_set.count(), Club.objects.count())

    def test_email_preview(self):
        """
        Ensure that the email preview page can load without any issues.
        """
        resp = self.client.get(reverse("email-preview"))
        self.assertEqual(resp.status_code, 200, resp.content)

        # Test with a valid email template - should load without error and have content
        resp = self.client.get(reverse("email-preview") + "?email=invite")
        self.assertEqual(resp.status_code, 200, resp.content)
        content = resp.content.decode("utf-8")
        self.assertIn('id="email"', content)
        self.assertIn('id="text-email"', content)
        self.assertIn("variables", content)
        self.assertIn("Join", content)  # Content from the invite template
        self.assertNotIn("Template Not Found", content)
        self.assertNotIn('class="error"', content)  # Should not have error styling

        # Test with a non-existent template - should show error gracefully
        resp = self.client.get(reverse("email-preview") + "?email=nonexistent_template")
        self.assertEqual(resp.status_code, 200, resp.content)
        content = resp.content.decode("utf-8")
        self.assertIn("Template Not Found", content)
        self.assertIn('class="error"', content)

    def test_list_email_invites(self):
        """
        Ensure that listing the email invitations endpoint works without any issues.
        """
        # login to account
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.get(reverse("email-invites"))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertIsInstance(resp.data, list)

    def test_user_profile(self):
        """
        Test the user profile endpoint.
        """
        # ensure profile endpoint is public
        profile = self.user4.profile
        profile.show_profile = True
        profile.save()

        # create some clubs
        Club.objects.bulk_create(
            [
                Club(
                    name=f"Public Membership Club {i}",
                    code=f"pub-mem-club-{i}",
                    approved=True,
                    email="test-pub-{i}@example.com",
                )
                for i in range(10)
            ]
        )

        # create an unapproved club, this should not show up
        Club.objects.create(
            name="Unapproved 10",
            code="pub-mem-club-10",
            approved=None,
            active=True,
            email="test-pub-10@example.com",
        )

        # add some public and private memberships
        for i in range(11):
            Membership.objects.create(
                club=Club.objects.get(code=f"pub-mem-club-{i}"),
                person=self.user4,
                active=True,
                public=i < 5 or i == 10,
            )

        resp = self.client.get(
            reverse("users-detail", kwargs={"username": self.user4.username})
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        # ensure fields exist
        self.assertEqual(resp.data["username"], self.user4.username)
        self.assertIn("clubs", resp.data, resp.content)

        # ensure correct club codes
        actual_club_codes = set(c["code"] for c in resp.data["clubs"])
        expected_club_codes = set(f"pub-mem-club-{i}" for i in range(5))
        self.assertEqual(actual_club_codes, expected_club_codes)

        # make sure there are no duplicate clubs
        self.assertEqual(
            len(actual_club_codes), len(resp.data["clubs"]), resp.data["clubs"]
        )

    def test_alumni_page(self):
        """
        Ensure alumni page can be seen
        """
        now = timezone.now()
        for i, user in enumerate([self.user1, self.user2, self.user3]):
            profile = user.profile
            profile.graduation_year = now.year - 3
            profile.save()
            Membership.objects.create(
                person=user, club=self.club1, public=i <= 1, active=False
            )

        # fetch alumni page
        resp = self.client.get(reverse("clubs-alumni", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [403], resp.content)

        self.client.login(username=self.user4.username, password="test")
        resp = self.client.get(reverse("clubs-alumni", args=(self.club1.code,)))
        self.assertIn(resp.status_code, [200], resp.content)
        data = resp.json()

        # ensure grouped by years
        self.assertIn(str(now.year - 3), data, resp.content)

        # ensure private memberships not shown
        self.assertEqual(len(data[str(now.year - 3)]), 2, resp.content)

    def test_execute_script(self):
        manage_club = Permission.objects.get(
            codename="manage_club", content_type__app_label="clubs"
        )
        self.user2.user_permissions.add(manage_club)
        self.client.login(username=self.user2.username, password="test")

        resp = self.client.get(reverse("scripts"))
        self.assertEqual(resp.status_code, 403, resp.content)

        run_scripts = Permission.objects.get(
            codename="run_management_scripts", content_type__app_label="clubs"
        )
        self.user4.user_permissions.add(run_scripts)
        self.client.login(username=self.user4.username, password="test")

        resp = self.client.get(reverse("scripts"))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertIsInstance(resp.data, list, resp.content)

        resp = self.client.post(reverse("scripts"), {"action": "find_broken_images"})
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertIn("output", resp.data, resp.content)

    def test_permission_lookup(self):
        permissions = [
            "clubs.approve_club",
            "clubs.delete_club",
            "clubs.generate_reports",
            f"clubs.manage_club:{self.club1.code}",
            f"clubs.delete_club:{self.club1.code}",
        ]

        # check permissions checker endpoint
        def check():
            resp = self.client.get(
                reverse("users-permission"), {"perm": ",".join(permissions)}
            )
            self.assertIn(resp.status_code, [200], resp.content)

            data = resp.json()
            self.assertIn("permissions", data)

            for perm in permissions:
                self.assertIn(perm, data["permissions"])

            return data["permissions"]

        # check as unauthenticated user
        data = check()

        # ensure unauthenticated user does not have access to anything
        for perm in permissions:
            self.assertFalse(data[perm], perm)

        # add officer to club
        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )

        # add special permission to user
        content_type = ContentType.objects.get_for_model(Club)
        perm = Permission.objects.get(
            codename="approve_club", content_type=content_type
        )
        self.user4.user_permissions.add(perm)

        # login to officer account
        self.client.login(username=self.user4.username, password="test")
        self.assertTrue(
            Membership.objects.filter(club=self.club1, person=self.user4).exists()
        )

        # check as authenticated user
        data = check()

        # ensure officer account has manage club permissions
        self.assertTrue(data[f"clubs.manage_club:{self.club1.code}"], data)

        # ensure added permission has taken effect
        self.assertTrue(data["clubs.approve_club"], data)

        # login to superuser account
        self.client.login(username=self.user5.username, password="test")
        if not self.user5.is_superuser:
            self.user5.is_staff = True
            self.user5.is_superuser = True
            self.user5.save()

        # check as superuser
        data = check()

        # ensure superuser has access to everything
        for perm in permissions:
            self.assertTrue(data[perm], perm)

    def test_zoom_add_meeting(self):
        # setup fair event
        self.event1.type = Event.FAIR
        self.event1.url = None
        self.event1.save()

        # try creating meeting as officer of club
        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        output_url = "https://www.example.com/"
        ret = MagicMock()
        ret.status_code = 200
        ret.json.return_value = {"join_url": output_url}

        with patch("clubs.views.zoom_api_call", return_value=ret):
            resp = self.client.post(
                "{}?format=json&event={}".format(
                    reverse("users-zoom-meeting"), self.event1.id
                ),
                content_type="application/json",
            )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        self.assertTrue(resp.data["success"], resp.content)
        self.event1.refresh_from_db()
        self.assertEqual(self.event1.url, output_url)

    def test_zoom_general_meeting_info(self):
        """
        Test the endpoint to retrieve all live information for a fair.
        """
        now = timezone.now()
        start_time = now - datetime.timedelta(days=1)
        end_time = now + datetime.timedelta(days=1)
        fair = ClubFair.objects.create(
            name="Example Fair",
            start_time=start_time,
            end_time=end_time,
            registration_end_time=now - datetime.timedelta(weeks=1),
        )
        ClubFairRegistration.objects.create(
            registrant=self.user1, club=self.event1.club, fair=fair
        )

        self.event1.type = Event.FAIR
        self.event1.save()

        self.event_showing1.start_time = start_time
        self.event_showing1.end_time = end_time
        self.event_showing1.save()

        ZoomMeetingVisit.objects.bulk_create(
            ZoomMeetingVisit(
                event=self.event1,
                person=[self.user1, self.user2, self.user3, self.user4, self.user5][i],
                join_time=start_time + datetime.timedelta(hours=1),
                leave_time=start_time
                + datetime.timedelta(hours=1)
                + datetime.timedelta(minutes=i),
                meeting_id="",
                participant_id="",
            )
            for i in range(5)
        )

        self.client.login(username=self.user1.username, password="test")

        resp = self.client.get(reverse("clubfairs-live", args=(fair.id,)))
        self.assertIn(resp.status_code, [200], resp.content)
        self.assertIn(self.event1.id, resp.data, resp.content)
        self.assertEqual(
            resp.data[self.event1.id]["participant_count"], 0, resp.content
        )
        self.assertEqual(resp.data[self.event1.id]["already_attended"], 5, resp.content)
        self.assertEqual(
            resp.data[self.event1.id]["median"],
            datetime.timedelta(minutes=2).total_seconds(),
            resp.content,
        )

    def test_event_add_meeting(self):
        """
        Test manually adding a meeting link without the Zoom page, but having their
        account linked. This should go through.
        """
        self.event1.type = Event.FAIR
        self.event1.url = None
        self.event1.save()

        Membership.objects.create(
            person=self.user4, club=self.club1, role=Membership.ROLE_OFFICER
        )
        self.client.login(username=self.user4.username, password="test")
        self.assertFalse(self.user4.is_superuser)

        resp = self.client.patch(
            reverse("club-events-detail", args=(self.club1.code, self.event1.pk)),
            {"url": "https://upenn.zoom.us/j/123456789"},
            content_type="application/json",
        )
        self.event1.refresh_from_db()
        self.assertIn("url", resp.data, resp.content)
        self.assertTrue(self.event1.url, resp.content)

    def test_club_approval_response_templates(self):
        """
        Test operations and permissions for club approval response templates.
        """

        # Log in as superuser
        self.client.login(username=self.user5.username, password="test")

        # Create a new template
        resp = self.client.post(
            reverse("templates-list"),
            {
                "title": "Test template",
                "content": "This is a new template",
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201)

        # Create another template
        template = ClubApprovalResponseTemplate.objects.create(
            author=self.user5,
            title="Another template",
            content="This is another template",
        )

        # List templates
        resp = self.client.get(reverse("templates-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 2)

        # Update a template
        resp = self.client.patch(
            reverse("templates-detail", args=[template.id]),
            {"title": "Updated title"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # Verify update
        template.refresh_from_db()
        self.assertEqual(template.title, "Updated title")

        # Delete the template
        resp = self.client.delete(reverse("templates-detail", args=[template.id]))
        self.assertEqual(resp.status_code, 204)

        # Verify the template has been deleted
        self.assertIsNone(
            ClubApprovalResponseTemplate.objects.filter(id=template.id).first()
        )

        # Test non-superuser access restrictions
        self.client.logout()
        self.client.login(
            username=self.user4.username, password="test"
        )  # non-superuser

        # Non-superuser shouldn't be able to create a template
        resp = self.client.post(
            reverse("templates-list"),
            {"title": "Template", "content": "This should not exist"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_club_approval_response_template_rich_text(self):
        """
        Approval response template content is sanitized HTML and cannot be empty.
        """
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("templates-list"),
            {
                "title": "Rich template",
                "content": "<p>Missing <em>constitution</em>.</p><script>x</script>",
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        content = ClubApprovalResponseTemplate.objects.get(
            title="Rich template"
        ).content
        self.assertIn("<p>Missing <em>constitution</em>.</p>", content)
        self.assertNotIn("<script>", content)

        resp = self.client.post(
            reverse("templates-list"),
            {"title": "Empty template", "content": "<p> </p>"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)

        resp = self.client.post(
            reverse("templates-list"),
            {"title": "Heading template", "content": "<h2>Missing details</h2>"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_ownership_requests_create_and_view(self):
        """
        Test the ownership requests creation and viewing permissions
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Requester can create ownership request and email is sent
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2
            ).count(),
            1,
        )

        # Requester can check own ownership requests
        resp = self.client.get(reverse("ownership-requests-list"))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

        # Requester can check own ownership request to a club
        resp = self.client.get(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["club"], self.club1.code, resp.content)

        # Requester cannot check club's ownership requests
        resp = self.client.get(
            reverse("club-ownership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can check club's ownership requests
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

        # Owner can check club's ownership requests for specific user
        resp = self.client.get(
            reverse(
                "club-ownership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["club"], self.club1.code, resp.content)

    def test_ownership_requests_withdraw(self):
        """
        Test the ownership requests withdraw feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        OwnershipRequest.objects.filter(club=self.club1, requester=self.user2).update(
            created_at=timezone.now() - timezone.timedelta(days=8)
        )

        # Requester can withdraw
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.delete(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)
        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2, status=OwnershipRequest.WITHDRAWN
            ).count(),
            1,
        )

        resp = self.client.get(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 404, resp.content)

        # Owner and superuser cannot see withdrawn requests

        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 0, resp.content)

        # Recreate ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        # Owner can see recreated ownership requests

        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

    def test_ownership_requests_accept(self):
        """
        Test the ownership requests accept feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        # Requester cannot accept requests
        resp = self.client.post(
            reverse(
                "club-ownership-requests-accept",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can accept requests
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.post(
            reverse(
                "club-ownership-requests-accept",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
            ).count(),
            0,
        )

        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2, status=OwnershipRequest.ACCEPTED
            ).count(),
            1,
        )

        self.assertEqual(
            Membership.objects.filter(
                club=self.club1, person=self.user2, role=Membership.ROLE_OWNER
            ).count(),
            1,
        )

    def test_ownership_requests_destroy(self):
        """
        Test the ownership requests destroy (denial of request) feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        # Requester cannot destroy requests
        resp = self.client.delete(
            reverse(
                "club-ownership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can destroy requests
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.delete(
            reverse(
                "club-ownership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
            ).count(),
            0,
        )

        self.assertEqual(
            OwnershipRequest.objects.filter(
                club=self.club1, requester=self.user2, status=OwnershipRequest.DENIED
            ).count(),
            1,
        )

        self.assertEqual(
            Membership.objects.filter(
                club=self.club1, person=self.user2, role=Membership.ROLE_OWNER
            ).count(),
            0,
        )

    def test_ownership_requests_list_all(self):
        """
        Test the ownership requests list all requests feature
        """

        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-all", args=("anystring",))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 0, resp.content)

        OwnershipRequest.objects.create(
            club=self.club1,
            requester=self.user2,
        )
        OwnershipRequest.objects.filter(
            club=self.club1,
            requester=self.user2,
        ).update(created_at=timezone.now() - timezone.timedelta(days=1))

        OwnershipRequest.objects.create(
            club=self.club1,
            requester=self.user3,
        )
        OwnershipRequest.objects.filter(
            club=self.club1,
            requester=self.user3,
        ).update(created_at=timezone.now() - timezone.timedelta(days=100))

        OwnershipRequest.objects.create(
            club=self.club1,
            requester=self.user4,
        )
        OwnershipRequest.objects.filter(
            club=self.club1,
            requester=self.user4,
        ).update(created_at=timezone.now() - timezone.timedelta(days=10))

        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-all", args=("anystring",))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 3, resp.content)

        # Check oldest requests first
        self.assertEqual(resp.json()[0]["username"], self.user3.username, resp.content)
        self.assertEqual(resp.json()[1]["username"], self.user4.username, resp.content)
        self.assertEqual(resp.json()[2]["username"], self.user2.username, resp.content)

    def test_membership_requests_create_and_view(self):
        """
        Test the membership requests creation and viewing permissions
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("membership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(
            MembershipRequest.objects.filter(
                club=self.club1, requester=self.user2
            ).count(),
            1,
        )
        self.assertEqual(len(mail.outbox), 1, mail.outbox)

        # Requester can check own membership requests
        resp = self.client.get(reverse("membership-requests-list"))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

        # Requester can check own membership request to a club
        resp = self.client.get(
            reverse("membership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["club"], self.club1.code, resp.content)

        # Requester cannot check club's membership requests
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can check club's membership requests
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

        # Owner can check club's membership requests for specific user
        resp = self.client.get(
            reverse(
                "club-membership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["club"], self.club1.code, resp.content)

    def test_membership_requests_withdraw(self):
        """
        Test the membership requests withdraw feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("membership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        # Requester can withdraw
        resp = self.client.delete(
            reverse("membership-requests-detail", args=(self.club1.code,))
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)
        self.assertEqual(
            MembershipRequest.objects.filter(
                club=self.club1, requester=self.user2, withdrawn=True
            ).count(),
            1,
        )

        # Requester cannot see withdrawn request
        resp = self.client.get(
            reverse("membership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 404, resp.content)

        # Owner cannot see withdrawn request
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 0, resp.content)

        # Recreate membership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("membership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(
            MembershipRequest.objects.filter(
                club=self.club1, requester=self.user2
            ).count(),
            1,
        )

        # Email are not resent
        self.assertEqual(len(mail.outbox), 1, mail.outbox)

        # Owner can see recreated membership request
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.get(
            reverse("club-membership-requests-list", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.json()), 1, resp.content)

    def test_membership_requests_accept(self):
        """
        Test the membership requests accept feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("membership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        # Requester cannot accept membership requests
        resp = self.client.post(
            reverse(
                "club-membership-requests-accept",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can accept membership requests
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.post(
            reverse(
                "club-membership-requests-accept",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        self.assertEqual(
            MembershipRequest.objects.filter(
                club=self.club1, requester=self.user2
            ).count(),
            0,
        )

        self.assertEqual(
            Membership.objects.filter(
                club=self.club1,
                person=self.user2,
            ).count(),
            1,
        )

    def test_membership_requests_destroy(self):
        """
        Test the membership requests destroy (denial of request) feature
        """

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("membership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )

        # Requester cannot destroy membership requests
        resp = self.client.delete(
            reverse(
                "club-membership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # Owner can accept membership requests
        self.client.login(username=self.user1.username, password="test")

        resp = self.client.delete(
            reverse(
                "club-membership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertIn(resp.status_code, [200, 204], resp.content)

        self.assertEqual(
            MembershipRequest.objects.filter(
                club=self.club1, requester=self.user2
            ).count(),
            0,
        )

        self.assertEqual(
            Membership.objects.filter(
                club=self.club1,
                person=self.user2,
            ).count(),
            0,
        )

    def _create_email_blast_memberships(self):
        Membership.objects.create(
            club=self.club1, person=self.user1, role=Membership.ROLE_OWNER, active=True
        )
        Membership.objects.create(
            club=self.club1,
            person=self.user2,
            role=Membership.ROLE_OFFICER,
            active=True,
        )
        Membership.objects.create(
            club=self.club1, person=self.user3, role=Membership.ROLE_MEMBER, active=True
        )
        Membership.objects.create(
            club=self.club1,
            person=self.user4,
            role=Membership.ROLE_OFFICER,
            active=False,
        )

    def test_email_blast_permissions_and_invalid_requests(self):
        # anonymous users cannot send email blasts
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

        self._create_email_blast_memberships()

        # regular club member cannot send email blasts
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

        # is_staff alone no longer grants email blast access
        staff_user = get_user_model().objects.create_user(
            "email-blast-staff",
            "email-blast-staff@example.com",
            "test",
        )
        staff_user.is_staff = True
        staff_user.save()

        self.assertFalse(staff_user.is_superuser)
        self.client.login(username=staff_user.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

        # manage_club alone no longer grants email blast access
        manage_club = Permission.objects.get(
            codename="manage_club", content_type__app_label="clubs"
        )
        self.user2.user_permissions.add(manage_club)

        self.assertFalse(self.user2.is_staff)
        self.assertFalse(self.user2.is_superuser)
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

        # the resource-specific permission grants email blast access
        send_email_blast = Permission.objects.get(
            codename="send_club_email_blast", content_type__app_label="clubs"
        )
        self.user2.user_permissions.add(send_email_blast)
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        mail.outbox.clear()

        # superusers can send email blasts
        superuser = get_user_model().objects.create_user(
            "email-blast-superuser",
            "email-blast-superuser@example.com",
            "test",
        )
        superuser.is_superuser = True
        superuser.save()

        self.assertFalse(superuser.is_staff)
        self.client.login(username=superuser.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        mail.outbox.clear()

        # test all required fields
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_blast_targets_recipients_by_role(self):
        self._create_email_blast_memberships()
        user_without_email = get_user_model().objects.create_user(
            "blank-email-user", "", "test"
        )
        Membership.objects.create(
            club=self.club1,
            person=user_without_email,
            role=Membership.ROLE_OWNER,
            active=True,
        )

        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("Blast sent to 1 recipient in 1 batch", resp.data["detail"])
        self.assertEqual(mail.outbox[-1].to, [settings.BRANDING_SITE_EMAIL])
        self.assertEqual(mail.outbox[-1].bcc, [self.user1.email])
        self.assertNotIn("", mail.outbox[-1].bcc)

        self.assertEqual(
            mail.outbox[-1].subject, f"Update from {settings.BRANDING_SITE_NAME}"
        )

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {
                "target": "officers",
                "subject": "Custom Blast Subject",
                "content": "test",
            },
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("Blast sent to 2 recipients in 1 batch", resp.data["detail"])
        self.assertEqual(mail.outbox[-1].to, [settings.BRANDING_SITE_EMAIL])
        self.assertEqual(
            set(mail.outbox[-1].bcc),
            {self.user1.email, self.user2.email},
        )
        self.assertEqual(mail.outbox[-1].subject, "Custom Blast Subject")

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "all", "subject": "   ", "content": "test"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("Blast sent to 3 recipients in 1 batch", resp.data["detail"])
        self.assertEqual(mail.outbox[-1].to, [settings.BRANDING_SITE_EMAIL])
        self.assertEqual(
            set(mail.outbox[-1].bcc),
            {self.user1.email, self.user2.email, self.user3.email},
        )
        self.assertEqual(
            mail.outbox[-1].subject, f"Update from {settings.BRANDING_SITE_NAME}"
        )

    def test_email_blast_sends_sanitized_html(self):
        self._create_email_blast_memberships()
        self.client.login(username=self.user5.username, password="test")

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {
                "target": "leaders",
                "content": (
                    '<p onclick="steal()">Hello <strong>leaders</strong></p>'
                    "<ul><li>Agenda</li></ul>"
                    "<script>alert(1)</script>"
                ),
            },
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        html, mimetype = mail.outbox[-1].alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("<p>Hello <strong>leaders</strong></p>", html)
        self.assertIn("<ul><li>Agenda</li></ul>", html)
        self.assertNotIn("onclick", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("white-space: pre-wrap", html)
        self.assertIn("Hello leaders", mail.outbox[-1].body)

        outbox_size = len(mail.outbox)
        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "<p>   </p>"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 400)
        self.assertEqual(len(mail.outbox), outbox_size)

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": "<h1>Heading only</h1>"},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("Heading only", mail.outbox[-1].body)

    def test_email_blast_image_only_content(self):
        self._create_email_blast_memberships()
        self.client.login(username=self.user5.username, password="test")

        for alt, expected_text in (
            ("", "[Image: https://example.com/flyer.png]"),
            (' alt="Club flyer"', "[Club flyer]"),
        ):
            with self.subTest(alt=alt):
                content = f'<img src="https://example.com/flyer.png"{alt}>'
                resp = self.client.post(
                    reverse("clubs-email-blast"),
                    {"target": "leaders", "content": content},
                    content_type="application/json",
                )

                self.assertEqual(resp.status_code, 200)
                self.assertIn(content, mail.outbox[-1].alternatives[0].content)
                self.assertIn(expected_text, mail.outbox[-1].body)

    def test_email_blast_preserves_plain_text_whitespace(self):
        self._create_email_blast_memberships()
        self.client.login(username=self.user5.username, password="test")
        content = "First line\n\nSecond   line"

        resp = self.client.post(
            reverse("clubs-email-blast"),
            {"target": "leaders", "content": content},
            content_type="application/json",
        )

        self.assertEqual(resp.status_code, 200)
        html = mail.outbox[-1].alternatives[0].content
        self.assertIn(f'white-space: pre-wrap;">{content}</div>', html)

    def test_email_blast_view_is_async(self):
        view_func = resolve(reverse("clubs-email-blast")).func
        self.assertEqual(view_func.actions, {"post": "email_blast"})
        self.assertTrue(inspect.iscoroutinefunction(view_func.cls.email_blast))

    def test_email_blast_batches_recipients(self):
        users = [
            get_user_model().objects.create_user(
                f"batch{i}", f"batch{i}@example.com", "test"
            )
            for i in range(5)
        ]
        Membership.objects.bulk_create(
            [
                Membership(
                    club=self.club1,
                    person=user,
                    role=Membership.ROLE_OFFICER,
                    active=True,
                )
                for user in users
            ]
        )

        self.client.login(username=self.user5.username, password="test")
        with (
            patch("clubs.views.EMAIL_BLAST_BCC_BATCH_SIZE", 2),
            patch("clubs.views.logger") as mocked_logger,
        ):
            resp = self.client.post(
                reverse("clubs-email-blast"),
                {"target": "officers", "content": "test"},
                content_type="application/json",
            )

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("Blast sent to 5 recipients in 3 batches", data["detail"])
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual([len(email.bcc) for email in mail.outbox], [2, 2, 1])
        self.assertEqual(
            [email.to for email in mail.outbox],
            [
                [settings.BRANDING_SITE_EMAIL],
                [settings.BRANDING_SITE_EMAIL],
                [settings.BRANDING_SITE_EMAIL],
            ],
        )
        self.assertEqual(
            mocked_logger.info.call_args.kwargs["extra"],
            {
                "target": "officers",
                "recipient_count": 5,
                "batch_count": 3,
                "sent_count": 5,
                "failed_count": 0,
            },
        )

    def test_email_blast_logs_failed_batch(self):
        users = [
            get_user_model().objects.create_user(
                f"failbatch{i}", f"failbatch{i}@example.com", "test"
            )
            for i in range(5)
        ]
        Membership.objects.bulk_create(
            [
                Membership(
                    club=self.club1,
                    person=user,
                    role=Membership.ROLE_OFFICER,
                    active=True,
                )
                for user in users
            ]
        )

        self.client.login(username=self.user5.username, password="test")
        with (
            patch("clubs.views.EMAIL_BLAST_BCC_BATCH_SIZE", 2),
            patch(
                "clubs.views.send_mail_helper",
                side_effect=[None, SMTPServerDisconnected("failed")],
            ) as mocked_send,
            patch("clubs.views.logger") as mocked_logger,
        ):
            resp = self.client.post(
                reverse("clubs-email-blast"),
                {"target": "officers", "content": "test"},
                content_type="application/json",
            )

        self.assertEqual(resp.status_code, 502)
        data = resp.json()
        self.assertEqual(data["batch_count"], 3)
        self.assertEqual(data["failed_batch"], 2)
        self.assertEqual(data["sent_count"], 2)
        self.assertEqual(mocked_send.call_count, 2)
        log_extra = mocked_logger.exception.call_args.kwargs["extra"]
        self.assertEqual(
            log_extra,
            {
                "target": "officers",
                "recipient_count": 5,
                "batch_count": 3,
                "batch_index": 2,
                "batch_size": 2,
                "sent_count": 2,
                "failed_count": 3,
            },
        )

    def test_application_submission_requires_complete_profile(self):
        """
        Test that users must have a complete profile (graduation year, school, major)
        before submitting a club application.
        """
        # Create a club application
        now = timezone.now()
        application = ClubApplication.objects.create(
            name="Test Application",
            club=self.club1,
            application_start_time=now - timezone.timedelta(days=1),
            application_end_time=now + timezone.timedelta(days=1),
            result_release_time=now + timezone.timedelta(days=2),
        )

        # Create a test question for the application
        question = application.questions.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Test question",
            word_limit=100,
        )

        # Login as user with incomplete profile
        self.client.login(username=self.user2.username, password="test")

        # Ensure user profile is incomplete
        profile = self.user2.profile
        profile.graduation_year = None
        profile.school.clear()
        profile.major.clear()
        profile.save()

        # Try to submit a response
        resp = self.client.post(
            reverse("users-question-response"),
            {
                "application": application.id,
                "questionIds": [str(question.id)],
                "committee": None,
                question.id: {"text": "Life is good we are done"},
            },
            content_type="application/json",
        )

        # Should get a 400 error with specific message
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertFalse(resp.data["success"], resp.content)
        self.assertIn("graduation year", resp.data["detail"].lower())
        self.assertIn("major", resp.data["detail"].lower())
        self.assertIn("school", resp.data["detail"].lower())

        # Make sure no submission was created
        self.assertEqual(
            ApplicationSubmission.objects.filter(
                user=self.user2, application=application
            ).count(),
            0,
        )

        # Complete the profile
        school = School.objects.create(
            name="Rajiv Gandhi School of Cope", is_graduate=False
        )
        major = Major.objects.create(name="Coping")
        profile.graduation_year = now.year + 1
        profile.school.add(school)
        profile.major.add(major)
        profile.save()

        # Try submitting again
        resp = self.client.post(
            reverse("users-question-response"),
            {
                "application": application.id,
                "questionIds": [str(question.id)],
                "committee": None,
                question.id: {"text": "Life is good we are done"},
            },
            content_type="application/json",
        )

        # Should succeed
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(
            isinstance(resp.data, list) or resp.data.get("success", True), resp.content
        )

        # Verify submission was created
        self.assertEqual(
            ApplicationSubmission.objects.filter(
                user=self.user2, application=application
            ).count(),
            1,
        )

    def test_category_viewset_permissions(self):
        """Test basic permissions for CategoryViewSet."""
        category = Category.objects.create(name="Test Category")

        # Test user can list categories
        resp = self.client.get(reverse("categories-list"))
        self.assertEqual(resp.status_code, 200)

        # Test user can retrieve category
        resp = self.client.get(reverse("categories-detail", args=[category.id]))
        self.assertEqual(resp.status_code, 200)

        # test user cannot create categories
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("categories-list"),
            {"name": "New Category"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

        # Test authed user can't create categories
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("categories-list"),
            {"name": "New Category"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 405)

    def test_eligibility_viewset_permissions(self):
        """Test basic permissions for EligibilityViewSet."""
        eligibility = Eligibility.objects.create(name="Test Eligibility 1")

        # Test user can list eligibilities
        resp = self.client.get(reverse("eligibilities-list"))
        self.assertEqual(resp.status_code, 200)

        # Test user can retrieve specific eligibility
        resp = self.client.get(reverse("eligibilities-detail", args=[eligibility.id]))
        self.assertEqual(resp.status_code, 200)

        # Test user cannot create eligibilities
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("eligibilities-list"),
            {"name": "New Eligibility"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

        # Test authed user can't create eligibilities
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("eligibilities-list"),
            {"name": "New Eligibility"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 405)

    def test_classification_viewset_permissions(self):
        """Test basic permissions for ClassificationViewSet."""
        classification = Classification.objects.create(
            name="Test Classification", symbol="TEST"
        )

        # Test user can list classifications
        resp = self.client.get(reverse("classifications-list"))
        self.assertEqual(resp.status_code, 200)

        # Test user can retrieve specific classification
        resp = self.client.get(
            reverse("classifications-detail", args=[classification.name])
        )
        self.assertEqual(resp.status_code, 200)

        # Test user cannot create classifications
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("classifications-list"),
            {"name": "New Classification", "symbol": "NEW"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

        # Test authed user can't create classifications
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("classifications-list"),
            {"name": "New Classification", "symbol": "NEW"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 405)

    def test_designation_viewset_permissions(self):
        """Test basic permissions for DesignationViewSet."""
        designation = Designation.objects.create(name="Test Designation")

        # Test user can list designations
        resp = self.client.get(reverse("designations-list"))
        self.assertEqual(resp.status_code, 200)

        # Test user can retrieve specific designation
        resp = self.client.get(reverse("designations-detail", args=[designation.name]))
        self.assertEqual(resp.status_code, 200)

        # Test user cannot create designations
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("designations-list"),
            {"name": "New Designation"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

        # Test authed user can't create designations
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("designations-list"),
            {"name": "New Designation"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 405)

    def test_type_viewset_permissions(self):
        """Test basic permissions for TypeViewSet."""
        type_obj = Type.objects.create(name="Test Type", symbol="TEST")

        # Test user can list types
        resp = self.client.get(reverse("types-list"))
        self.assertEqual(resp.status_code, 200)

        # Test user can retrieve specific type
        resp = self.client.get(reverse("types-detail", args=[type_obj.name]))
        self.assertEqual(resp.status_code, 200)

        # Test user cannot create types
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse("types-list"),
            {"name": "New Type", "symbol": "NEW"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

        # Test authed user can't create types
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.post(
            reverse("types-list"),
            {"name": "New Type", "symbol": "NEW"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 405)

    def test_club_description_word_limit(self):
        """
        Test that club descriptions cannot exceed 150 words on creation or update,
        but existing long descriptions are preserved on unrelated PATCH updates.
        """
        self.client.login(username=self.user5.username, password="test")

        long_description = "<p><b>" + " ".join(["word"] * 151) + "</b></p>"
        short_description = "<div><i>" + " ".join(["word"] * 149) + "</i></div>"

        # 1. Test failing creation with long description
        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                code="long-desc-club",
                name="Long Desc Club",
                description=long_description,
                email="long@example.com",
            ),
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("cannot exceed 150 words", str(resp.content))

        # 2. Test successful creation with short description
        resp = self.client.post(
            reverse("clubs-list"),
            self.club_registration_data(
                name="Short Desc Club",
                code="short-desc-club",
                description=short_description,
                email="short@example.com",
            ),
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)
        club = Club.objects.get(code="short-desc-club")
        self.assertEqual(club.description, short_description)

        # 3. Test failing update with long description
        resp = self.client.patch(
            reverse("clubs-detail", args=(club.code,)),
            {"description": long_description},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("cannot exceed 150 words", str(resp.content))

        # 4. Test PATCHing other fields on a club with an existing long description
        # Create club with long description, bypassing serializer validation
        long_desc_club = Club.objects.create(
            code="long-desc-existing",
            name="Long Desc Existing",
            description=long_description,
            approved=True,
            active=True,
        )

        # PATCH a different field
        resp = self.client.patch(
            reverse("clubs-detail", args=(long_desc_club.code,)),
            {"subtitle": "A new subtitle"},
            content_type="application/json",
        )
        self.assertIn(resp.status_code, [200, 201], resp.content)

        # Verify the description is unchanged and the subtitle is updated
        long_desc_club.refresh_from_db()
        self.assertEqual(long_desc_club.description, long_description)
        self.assertEqual(long_desc_club.subtitle, "A new subtitle")

    def test_ownership_requests_6month_cooldown_rule(self):
        """
        Test the 6-month cooldown rule for ownership requests
        """
        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Test 1: No previous request - should allow new request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        # Test 2: Pending request within 6 months - should deny new request
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)

        # Test 3: Withdrawn request within 6 months - should allow resubmission
        ownership_request = OwnershipRequest.objects.get(
            club=self.club1, requester=self.user2
        )
        ownership_request.status = OwnershipRequest.WITHDRAWN
        ownership_request.save()

        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        # Verify the same request object was reused
        ownership_request.refresh_from_db()
        self.assertEqual(ownership_request.status, OwnershipRequest.PENDING)

        # Test 4: Accepted request within 6 months - should deny new request
        ownership_request.status = OwnershipRequest.ACCEPTED
        ownership_request.save()

        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)

        # Test 5: Denied request within 6 months - should deny new request
        ownership_request.status = OwnershipRequest.DENIED
        ownership_request.save()

        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400, resp.content)

        # Test 6: Request older than 6 months - should allow new request
        ownership_request.created_at = timezone.now() - timezone.timedelta(days=200)
        ownership_request.save()

        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_ownership_requests_withdrawal_validation(self):
        """
        Test that withdrawal only works on pending requests
        """
        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        ownership_request = OwnershipRequest.objects.get(
            club=self.club1, requester=self.user2
        )

        # Test withdrawing pending request - should work
        resp = self.client.delete(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(resp.status_code, 204, resp.content)
        ownership_request.refresh_from_db()
        self.assertEqual(ownership_request.status, OwnershipRequest.WITHDRAWN)

        # Test withdrawing already withdrawn request - should fail
        resp = self.client.delete(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(
            resp.status_code, 404, resp.content
        )  # Not found in user's pending requests

        # Test withdrawing accepted request - should fail
        ownership_request.status = OwnershipRequest.ACCEPTED
        ownership_request.save()

        # Create a new pending request to test withdrawal validation
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
        )

        # Manually set the accepted request back to pending to test validation
        ownership_request.status = OwnershipRequest.ACCEPTED
        ownership_request.save()

        # Try to withdraw the accepted request (this should fail in the viewset)
        # We need to test this through the API, but first create a pending request
        OwnershipRequest.objects.filter(
            club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
        ).delete()

        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user2, status=OwnershipRequest.ACCEPTED
        )

        # This should fail because the request is not pending
        resp = self.client.delete(
            reverse("ownership-requests-detail", args=(self.club1.code,))
        )
        self.assertEqual(
            resp.status_code, 404, resp.content
        )  # Not found in user's pending requests

    def test_ownership_requests_email_notifications(self):
        """
        Test email notifications for accept/deny actions
        """
        from django.core import mail

        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create ownership request
        self.client.login(username=self.user2.username, password="test")
        resp = self.client.post(
            reverse("ownership-requests-list"),
            {"club": self.club1.code},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201, resp.content)

        # Test accept email notification
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.post(
            reverse(
                "club-ownership-requests-accept",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        # Check that acceptance email was sent
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Ownership Request Accepted", mail.outbox[0].subject)
        self.assertIn(self.user2.email, mail.outbox[0].to)
        self.assertIn(self.club1.name, mail.outbox[0].body)

        # Create another request for deny test
        self.client.login(username=self.user2.username, password="test")
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
        )

        # Test deny email notification
        self.client.login(username=self.user1.username, password="test")
        resp = self.client.delete(
            reverse(
                "club-ownership-requests-detail",
                kwargs={
                    "club_code": self.club1.code,
                    "requester__username": self.user2.username,
                },
            )
        )
        self.assertEqual(resp.status_code, 204, resp.content)

        # Check that denial email was sent
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("Ownership Request Denied", mail.outbox[1].subject)
        self.assertIn(self.user2.email, mail.outbox[1].to)
        self.assertIn(self.club1.name, mail.outbox[1].body)

    def test_ownership_requests_admin_view_only_pending(self):
        """
        Test that admin view only shows pending requests
        """
        Membership.objects.create(
            person=self.user1, club=self.club1, role=Membership.ROLE_OWNER
        )

        # Create requests with different statuses
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user2, status=OwnershipRequest.PENDING
        )
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user3, status=OwnershipRequest.ACCEPTED
        )
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user4, status=OwnershipRequest.DENIED
        )
        OwnershipRequest.objects.create(
            club=self.club1, requester=self.user5, status=OwnershipRequest.WITHDRAWN
        )

        # Test admin view (superuser)
        self.client.login(username=self.user5.username, password="test")
        resp = self.client.get(
            reverse("club-ownership-requests-all", args=("anystring",))
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        # Should only show pending request
        self.assertEqual(len(resp.json()), 1)
        self.assertEqual(resp.json()[0]["username"], self.user2.username)


class HealthTestCase(TestCase):
    def test_health(self):
        url = reverse("health")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {"message": "OK"})


class RegistrationQueueSettingsTestCase(TestCase):
    """
    Test the registration queue settings view.
    """

    def setUp(self):
        self.client = Client()

        self.user = get_user_model().objects.create_user(
            "user", "user@example.com", "password"
        )
        self.superuser = get_user_model().objects.create_user(
            "super", "super@example.com", "password", is_superuser=True
        )

    def test_get_settings_permissions(self):
        # unauthenticated users can't access
        resp = self.client.get(reverse("queue-settings"))
        self.assertEqual(resp.status_code, 403, resp.content)

        # non-superusers can access
        self.client.login(username="user", password="password")
        resp = self.client.get(reverse("queue-settings"))
        self.assertEqual(resp.status_code, 200, resp.content)

        # superusers can access
        self.client.login(username="super", password="password")
        resp = self.client.get(reverse("queue-settings"))
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertIn("reapproval_queue_open", data)
        self.assertIn("new_approval_queue_open", data)

    def test_update_settings(self):  # manual non-scheduled updates
        # manage_club alone cannot update queue settings
        self.user.user_permissions.add(
            Permission.objects.get(
                codename="manage_club", content_type__app_label="clubs"
            )
        )
        self.client.login(username="user", password="password")
        resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps(
                {"reapproval_queue_open": False, "new_approval_queue_open": False}
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403, resp.content)

        # resource-specific permission can update settings
        self.user.user_permissions.add(
            Permission.objects.get(
                codename="manage_registration_queue",
                content_type__app_label="clubs",
            )
        )
        resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps(
                {"reapproval_queue_open": False, "new_approval_queue_open": False}
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        # superusers can update
        self.client.login(username="super", password="password")
        resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps(
                {"reapproval_queue_open": False, "new_approval_queue_open": False}
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertFalse(data["reapproval_queue_open"])
        self.assertFalse(data["new_approval_queue_open"])

        resp = self.client.get(reverse("queue-settings"))
        data = resp.json()
        self.assertFalse(data["reapproval_queue_open"])
        self.assertFalse(data["new_approval_queue_open"])

    def test_schedule_queue_flips(self):
        self.user.user_permissions.add(
            Permission.objects.get(
                codename="manage_registration_queue",
                content_type__app_label="clubs",
            )
        )
        self.client.login(username="user", password="password")
        past_time = timezone.now() - timezone.timedelta(hours=1)

        # setting schedule date with past datetime fails
        reapproval_resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps({"reapproval_date_of_next_flip": past_time.isoformat()}),
            content_type="application/json",
        )
        new_approval_resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps({"new_approval_date_of_next_flip": past_time.isoformat()}),
            content_type="application/json",
        )
        self.assertEqual(reapproval_resp.status_code, 400, reapproval_resp.content)
        self.assertEqual(new_approval_resp.status_code, 400, new_approval_resp.content)

        # settings with future datetime works and changes database accordingly
        valid_time = timezone.now() + timezone.timedelta(hours=1)
        resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps(
                {
                    "reapproval_date_of_next_flip": valid_time.isoformat(),
                    "new_approval_date_of_next_flip": valid_time.isoformat(),
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(
            isoparse(resp.data["reapproval_date_of_next_flip"]), valid_time
        )
        self.assertEqual(
            isoparse(resp.data["new_approval_date_of_next_flip"]), valid_time
        )

        manual_flip_resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps(
                {"reapproval_queue_open": False, "new_approval_queue_open": False}
            ),
            content_type="application/json",
        )
        # manual flips clear scheduled dates
        self.assertEqual(manual_flip_resp.status_code, 200, manual_flip_resp.content)
        self.assertEqual(manual_flip_resp.data["reapproval_date_of_next_flip"], None)
        self.assertEqual(manual_flip_resp.data["new_approval_date_of_next_flip"], None)

    def test_schedule_queue_flips_rejects_invalid_datetime_values(self):
        self.client.login(username="super", password="password")

        malformed_resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps({"reapproval_date_of_next_flip": "not-a-date"}),
            content_type="application/json",
        )
        self.assertEqual(malformed_resp.status_code, 400, malformed_resp.content)
        self.assertIn("error", malformed_resp.json())

        naive_resp = self.client.patch(
            reverse("queue-settings"),
            json.dumps({"new_approval_date_of_next_flip": "2026-02-12T10:00:00"}),
            content_type="application/json",
        )
        self.assertEqual(naive_resp.status_code, 400, naive_resp.content)
        self.assertIn("error", naive_resp.json())


class EventShowingTestCase(TestCase):
    """
    Test the EventShowing API endpoints not related to ticketing.
    """

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user1 = User.objects.create_user(
            "officer@example.com", "officer@example.com", "password"
        )
        cls.user2 = User.objects.create_user(
            "member@example.com", "member@example.com", "password"
        )
        cls.user3 = User.objects.create_user(
            "random@example.com", "random@example.com", "password"
        )

    def setUp(self):
        self.client = Client()

        # Create a test club
        self.club = Club.objects.create(
            code="showing-test-club",
            name="Showing Test Club",
            approved=True,
            email="showing@example.com",
        )

        # Add user1 as an officer and user2 as a member
        Membership.objects.create(
            person=self.user1, club=self.club, role=Membership.ROLE_OFFICER
        )
        Membership.objects.create(
            person=self.user2, club=self.club, role=Membership.ROLE_MEMBER
        )

        # Create a test event
        self.event = Event.objects.create(
            code="showing-test-event",
            club=self.club,
            name="Showing Test Event",
            creator=self.user1,
        )

        # Create a test event showing
        self.showing = EventShowing.objects.create(
            event=self.event,
            start_time=timezone.now() + timezone.timedelta(days=2),
            end_time=timezone.now() + timezone.timedelta(days=3),
            location="Test Location",
        )

    def test_list_showings(self):
        """
        Test that anyone can list event showings.
        """
        # Test unauthenticated user
        self.client.logout()
        response = self.client.get(reverse("event-showings-list", args=[self.event.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertIsNone(response.data[0]["location"])

        # Test member
        self.client.login(username=self.user2.username, password="password")
        response = self.client.get(reverse("event-showings-list", args=[self.event.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["location"], "Test Location")

        # Test officer
        self.client.login(username=self.user1.username, password="password")
        response = self.client.get(reverse("event-showings-list", args=[self.event.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["location"], "Test Location")

        # Test authenticated non-Penn user
        self.client.login(username=self.user3.username, password="password")
        response = self.client.get(reverse("event-showings-list", args=[self.event.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["location"], "Test Location")

    def test_retrieve_showing(self):
        """
        Test that anyone can retrieve a specific event showing.
        """
        self.client.logout()
        response = self.client.get(
            reverse("event-showings-detail", args=[self.event.id, self.showing.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["location"])

    def test_create_showing_permissions(self):
        """
        Test permissions for creating event showings.
        """
        new_showing_data = {
            "start_time": (timezone.now() + timezone.timedelta(days=5)).isoformat(),
            "end_time": (timezone.now() + timezone.timedelta(days=6)).isoformat(),
            "location": "New Location",
        }

        # Test unauthenticated user
        self.client.logout()
        response = self.client.post(
            reverse("club-events-showings-list", args=[self.club.code, self.event.id]),
            new_showing_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

        # Test member
        self.client.login(username=self.user2.username, password="password")
        response = self.client.post(
            reverse("club-events-showings-list", args=[self.club.code, self.event.id]),
            new_showing_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

        # Test officer
        self.client.login(username=self.user1.username, password="password")
        response = self.client.post(
            reverse("club-events-showings-list", args=[self.club.code, self.event.id]),
            new_showing_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["location"], "New Location")
        self.assertEqual(EventShowing.objects.count(), 2)

    def test_update_showing_permissions(self):
        """
        Test permissions for updating event showings.
        """
        update_data = {"location": "Updated Location"}

        # Test unauthenticated user
        self.client.logout()
        response = self.client.patch(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, self.showing.id],
            ),
            update_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

        # Test member
        self.client.login(username=self.user2.username, password="password")
        response = self.client.patch(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, self.showing.id],
            ),
            update_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

        # Test officer
        self.client.login(username=self.user1.username, password="password")
        response = self.client.patch(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, self.showing.id],
            ),
            update_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["location"], "Updated Location")

        # Verify database was updated
        self.showing.refresh_from_db()
        self.assertEqual(self.showing.location, "Updated Location")

    def test_delete_showing_permissions(self):
        """
        Test permissions for deleting event showings.
        """
        # Test unauthenticated user
        self.client.logout()
        response = self.client.delete(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, self.showing.id],
            )
        )
        self.assertEqual(response.status_code, 403)

        # Test member
        self.client.login(username=self.user2.username, password="password")
        response = self.client.delete(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, self.showing.id],
            )
        )
        self.assertEqual(response.status_code, 403)

        # Create a new showing for the officer test
        new_showing = EventShowing.objects.create(
            event=self.event,
            start_time=timezone.now() + timezone.timedelta(days=2),
            end_time=timezone.now() + timezone.timedelta(days=3),
            location="Test Location for Delete",
        )

        # Test officer
        self.client.login(username=self.user1.username, password="password")
        response = self.client.delete(
            reverse(
                "club-events-showings-detail",
                args=[self.club.code, self.event.id, new_showing.id],
            )
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(EventShowing.objects.filter(id=new_showing.id).count(), 0)

    def test_validation_event_time(self):
        """
        Test that start_time must be before end_time.
        """
        self.client.login(username=self.user1.username, password="password")
        invalid_showing_data = {
            "start_time": (timezone.now() + timezone.timedelta(days=6)).isoformat(),
            "end_time": (timezone.now() + timezone.timedelta(days=5)).isoformat(),
            "location": "Invalid Timing",
        }

        response = self.client.post(
            reverse("club-events-showings-list", args=[self.club.code, self.event.id]),
            invalid_showing_data,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "event start time must be before the end time", str(response.data).lower()
        )


class NormalizeCommitteesTestCase(TestCase):
    def setUp(self):
        self.club = Club.objects.create(code="club-a", name="Club A")

        now = timezone.now()
        self.app = ClubApplication.objects.create(
            name="Original App",
            club=self.club,
            application_start_time=now + timezone.timedelta(days=1),
            application_end_time=now + timezone.timedelta(days=2),
            result_release_time=now + timezone.timedelta(days=3),
        )

        # Simulate post-clone duplicate committees that would have suffixes
        self.design = ApplicationCommittee.objects.create(
            application=self.app, name="Design"
        )
        self.design_copy = ApplicationCommittee.objects.create(
            application=self.app, name="Design copy 1"
        )

        self.pm = ApplicationCommittee.objects.create(application=self.app, name="PM")
        self.pm_copy = ApplicationCommittee.objects.create(
            application=self.app, name="PM copy 1"
        )

        # Questions linking to the duplicate committee entries
        self.q1 = ApplicationQuestion.objects.create(application=self.app, prompt="Q1")
        self.q1.committees.add(self.design_copy)

        self.q2 = ApplicationQuestion.objects.create(application=self.app, prompt="Q2")
        self.q2.committees.add(self.design, self.pm_copy)

        # Submission that references a duplicate committee
        self.user = get_user_model().objects.create_user(
            username="alice", email="alice@example.com", password="test"
        )
        self.sub = ApplicationSubmission.objects.create(
            user=self.user,
            application=self.app,
            committee=self.pm_copy,
        )

    def test_normalize_committees_deduplicates_and_relinks(self):
        # Assert both original and copy committees exist before normalization
        original_names = set(
            ApplicationCommittee.objects.filter(application=self.app).values_list(
                "name", flat=True
            )
        )
        self.assertEqual(original_names, {"Design", "Design copy 1", "PM", "PM copy 1"})

        # Act
        self.app.normalize_committees()

        # Assert committees have been deduplicated by base name
        names = set(
            ApplicationCommittee.objects.filter(application=self.app).values_list(
                "name", flat=True
            )
        )
        self.assertEqual(names, {"Design", "PM"})

        # Questions should link only to canonical committees
        q1_committees = set(self.q1.committees.values_list("name", flat=True))
        q2_committees = set(self.q2.committees.values_list("name", flat=True))
        self.assertEqual(q1_committees, {"Design"})
        self.assertEqual(q2_committees, {"Design", "PM"})

        # Submission should be re-pointed to the canonical committee
        self.sub.refresh_from_db()
        self.assertIn(self.sub.committee.name, {"PM"})

    def test_normalize_committees_renames_copies_when_no_canonical_exists(self):
        # Delete the original committees, leaving only the copies
        self.design.delete()
        self.pm.delete()

        # Verify only copy committees remain
        remaining_names = set(
            ApplicationCommittee.objects.filter(application=self.app).values_list(
                "name", flat=True
            )
        )
        self.assertEqual(remaining_names, {"Design copy 1", "PM copy 1"})

        # Act
        self.app.normalize_committees()

        # Assert committees have been renamed to canonical names
        names = set(
            ApplicationCommittee.objects.filter(application=self.app).values_list(
                "name", flat=True
            )
        )
        self.assertEqual(names, {"Design", "PM"})

        # Questions should still link to the renamed committees
        q1_committees = set(self.q1.committees.values_list("name", flat=True))
        q2_committees = set(self.q2.committees.values_list("name", flat=True))
        self.assertEqual(q1_committees, {"Design"})  # q1 was linked to design_copy
        self.assertEqual(
            q2_committees, {"PM"}
        )  # q2 was linked to pm_copy (design was deleted)

        # Submission should be re-pointed to the renamed committee
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.committee.name, "PM")


class UserApplicationsViewTestCase(TestCase):
    """
    Tests for GET /api/user-applications/

    Covers:
    - Unauthenticated requests are rejected
    - The response is an envelope with saved_club_count and results
    - Applications from bookmarked / subscribed clubs appear when open
    - Closed applications from saved clubs do NOT appear unless submitted
    - Previously submitted applications appear regardless of open status
    - Orphaned submissions (deleted application) are excluded
    - Extensions make an expired application open for the extended user only
    - is_open, extension_end_time and effective_end_time reflect extensions
    - Outcomes are only exposed once the club has notified the applicant
    - bookmarked / subscribed flags, external_url and ordering
    """

    def setUp(self):
        self.client = Client()
        self.user = get_user_model().objects.create_user(
            username="testuser", password="test", email="test@example.com"
        )
        self.other_user = get_user_model().objects.create_user(
            username="otheruser", password="test", email="other@example.com"
        )
        self.url = reverse("user-applications")

        now = timezone.now()
        self.now = now

        self.club = Club.objects.create(code="test-club", name="Test Club", active=True)
        self.other_club = Club.objects.create(
            code="other-club", name="Other Club", active=True
        )

        # A currently open application on self.club
        self.active_app = ClubApplication.objects.create(
            name="Active App",
            club=self.club,
            application_start_time=now - datetime.timedelta(days=1),
            application_end_time=now + datetime.timedelta(days=7),
            result_release_time=now + datetime.timedelta(days=14),
        )

        # An application that has already closed on self.club
        self.closed_app = ClubApplication.objects.create(
            name="Closed App",
            club=self.club,
            application_start_time=now - datetime.timedelta(days=10),
            application_end_time=now - datetime.timedelta(days=1),
            result_release_time=now + datetime.timedelta(days=5),
        )

        # An open application on a club the user has no relationship with
        self.unrelated_app = ClubApplication.objects.create(
            name="Unrelated App",
            club=self.other_club,
            application_start_time=now - datetime.timedelta(days=1),
            application_end_time=now + datetime.timedelta(days=7),
            result_release_time=now + datetime.timedelta(days=14),
        )

    def _get(self):
        return self.client.get(self.url)

    def _results(self, response):
        return response.json()["results"]

    def _ids(self, response):
        return {item["id"] for item in self._results(response)}

    def _app(self, response, application):
        return next(d for d in self._results(response) if d["id"] == application.id)

    def test_unauthenticated_rejected(self):
        resp = self._get()
        self.assertEqual(resp.status_code, 403)

    def test_authenticated_empty_when_no_relationships(self):
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"saved_club_count": 0, "results": []})

    def test_active_app_visible_when_bookmarked(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.active_app.id, self._ids(resp))

    def test_active_app_visible_when_subscribed(self):
        Subscribe.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.active_app.id, self._ids(resp))

    def test_closed_app_not_visible_without_submission(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertNotIn(self.closed_app.id, self._ids(resp))

    def test_closed_app_visible_when_previously_submitted(self):
        ApplicationSubmission.objects.create(
            user=self.user, application=self.closed_app, committee=None
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertIn(self.closed_app.id, self._ids(resp))

    def test_unrelated_app_not_visible(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertNotIn(self.unrelated_app.id, self._ids(resp))

    def test_archived_club_bookmark_does_not_surface_its_application(self):
        # A bookmark can outlive the club: if it is later archived, the
        # club's page is gone, so an application discovered only through
        # that bookmark would be a dead link.
        self.club.archived = True
        self.club.save()
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertNotIn(self.active_app.id, self._ids(resp))
        self.assertEqual(resp.json()["saved_club_count"], 0)

    def test_inactive_or_unapproved_club_bookmark_still_surfaces_application(self):
        # Being unlisted from search (inactive this cycle, or pending /
        # rejected approval) does not take down the club's own page, so its
        # application should still show for a user who bookmarked it.
        self.club.active = False
        self.club.approved = False
        self.club.save()
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertIn(self.active_app.id, self._ids(resp))
        self.assertEqual(resp.json()["saved_club_count"], 1)

    def test_saved_club_count_counts_distinct_clubs(self):
        # bookmarked and subscribed to the same club counts once
        Favorite.objects.create(person=self.user, club=self.club)
        Subscribe.objects.create(person=self.user, club=self.club)
        Subscribe.objects.create(person=self.user, club=self.other_club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(resp.json()["saved_club_count"], 2)

    def test_saved_club_count_nonzero_with_empty_results(self):
        # saved a club, but it has no applications the user can see
        empty_club = Club.objects.create(
            code="empty-club", name="Empty Club", active=True
        )
        Favorite.objects.create(person=self.user, club=empty_club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(self._results(resp), [])
        self.assertEqual(resp.json()["saved_club_count"], 1)

    def test_submission_nested_in_application(self):
        committee = ApplicationCommittee.objects.create(
            name="Design", application=self.active_app
        )
        ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app, committee=committee
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.active_app)
        self.assertEqual(len(app_data["submissions"]), 1)
        self.assertEqual(app_data["submissions"][0]["committee"], "Design")

    def test_no_submission_returns_empty_submissions_list(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(self._app(resp, self.active_app)["submissions"], [])

    def test_null_committee_submission_shows_general_member(self):
        ApplicationSubmission.objects.create(
            user=self.user, application=self.closed_app, committee=None
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.closed_app)
        self.assertEqual(
            app_data["submissions"][0]["committee"],
            ClubApplication.DEFAULT_COMMITTEE,
        )

    def test_other_users_submissions_not_visible(self):
        ApplicationSubmission.objects.create(
            user=self.other_user, application=self.closed_app, committee=None
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        # closed_app should not appear at all (not saved, not submitted by testuser)
        self.assertNotIn(self.closed_app.id, self._ids(resp))

    def test_is_open_true_for_open_application(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertTrue(self._app(resp, self.active_app)["is_open"])

    def test_is_open_false_for_closed_application(self):
        ApplicationSubmission.objects.create(
            user=self.user, application=self.closed_app, committee=None
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertFalse(self._app(resp, self.closed_app)["is_open"])

    def test_extension_makes_expired_app_open_for_extended_user(self):
        # closed_app deadline has passed, but user has an extension still open
        ApplicationExtension.objects.create(
            user=self.user,
            application=self.closed_app,
            end_time=self.now + datetime.timedelta(days=3),
        )
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.closed_app.id, self._ids(resp))
        self.assertTrue(self._app(resp, self.closed_app)["is_open"])

    def test_expired_extension_does_not_make_app_open(self):
        ApplicationExtension.objects.create(
            user=self.user,
            application=self.closed_app,
            end_time=self.now - datetime.timedelta(hours=1),
        )
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        # Extension has expired, closed_app should not appear (no submission either)
        self.assertNotIn(self.closed_app.id, self._ids(resp))

    def test_extension_on_unrelated_club_does_not_include_app(self):
        # Extension for unrelated_app, but user hasn't saved other_club
        ApplicationExtension.objects.create(
            user=self.user,
            application=self.unrelated_app,
            end_time=self.now + datetime.timedelta(days=3),
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertNotIn(self.unrelated_app.id, self._ids(resp))

    def test_extension_end_time_null_without_extension(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertIsNone(self._app(resp, self.active_app)["extension_end_time"])

    def test_effective_end_time_uses_extension_when_later(self):
        extension_end = self.now + datetime.timedelta(days=3)
        ApplicationExtension.objects.create(
            user=self.user, application=self.closed_app, end_time=extension_end
        )
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.closed_app)
        self.assertEqual(isoparse(app_data["extension_end_time"]), extension_end)
        self.assertEqual(isoparse(app_data["effective_end_time"]), extension_end)

    def test_effective_end_time_uses_deadline_without_extension(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.active_app)
        self.assertEqual(
            isoparse(app_data["effective_end_time"]),
            self.active_app.application_end_time,
        )

    def test_outcome_pending_when_not_notified(self):
        # club set a status but never notified: nothing may leak
        ApplicationSubmission.objects.create(
            user=self.user,
            application=self.closed_app,
            committee=None,
            status=ApplicationSubmission.ACCEPTED,
            reason="Welcome aboard!",
            notified=False,
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        submission = self._app(resp, self.closed_app)["submissions"][0]
        self.assertEqual(submission["outcome"], "pending")
        self.assertNotIn("reason", submission)
        self.assertFalse(submission["outcome_released"])

    def test_outcome_pending_when_notified_but_status_pending(self):
        ApplicationSubmission.objects.create(
            user=self.user,
            application=self.closed_app,
            committee=None,
            status=ApplicationSubmission.PENDING,
            notified=True,
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        submission = self._app(resp, self.closed_app)["submissions"][0]
        self.assertEqual(submission["outcome"], "pending")

    def test_outcome_accepted_when_notified(self):
        ApplicationSubmission.objects.create(
            user=self.user,
            application=self.closed_app,
            committee=None,
            status=ApplicationSubmission.ACCEPTED,
            reason="Welcome aboard!",
            notified=True,
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        submission = self._app(resp, self.closed_app)["submissions"][0]
        self.assertEqual(submission["outcome"], "accepted")
        self.assertTrue(submission["outcome_released"])

    def test_outcome_rejected_after_written_when_notified(self):
        ApplicationSubmission.objects.create(
            user=self.user,
            application=self.closed_app,
            committee=None,
            status=ApplicationSubmission.REJECTED_AFTER_WRITTEN,
            reason="Not this time",
            notified=True,
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        submission = self._app(resp, self.closed_app)["submissions"][0]
        self.assertEqual(submission["outcome"], "rejected_after_written")

    def test_outcome_rejected_after_interview_when_notified(self):
        ApplicationSubmission.objects.create(
            user=self.user,
            application=self.closed_app,
            committee=None,
            status=ApplicationSubmission.REJECTED_AFTER_INTERVIEW,
            reason="Close call",
            notified=True,
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        submission = self._app(resp, self.closed_app)["submissions"][0]
        self.assertEqual(submission["outcome"], "rejected_after_interview")

    def test_bookmarked_only_flags(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.active_app)
        self.assertTrue(app_data["bookmarked"])
        self.assertFalse(app_data["subscribed"])

    def test_subscribed_only_flags(self):
        Subscribe.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.active_app)
        self.assertFalse(app_data["bookmarked"])
        self.assertTrue(app_data["subscribed"])

    def test_bookmarked_and_subscribed_flags(self):
        Favorite.objects.create(person=self.user, club=self.club)
        Subscribe.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.active_app)
        self.assertTrue(app_data["bookmarked"])
        self.assertTrue(app_data["subscribed"])

    def test_flags_false_for_submitted_but_unsaved_club(self):
        ApplicationSubmission.objects.create(
            user=self.user, application=self.closed_app, committee=None
        )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        app_data = self._app(resp, self.closed_app)
        self.assertFalse(app_data["bookmarked"])
        self.assertFalse(app_data["subscribed"])

    def test_external_url_null_when_blank(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertIsNone(self._app(resp, self.active_app)["external_url"])

    def test_external_url_returned_raw_when_set(self):
        self.active_app.external_url = "https://example.com/apply"
        self.active_app.save()
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(
            self._app(resp, self.active_app)["external_url"],
            "https://example.com/apply",
        )

    def test_season_reflects_start_time(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(
            self._app(resp, self.active_app)["season"], self.active_app.season
        )

    def test_ordering_is_deterministic_by_end_time_then_pk(self):
        # a second application sharing the closed app's deadline, to pin the
        # secondary pk ordering
        tied_app = ClubApplication.objects.create(
            name="Tied App",
            club=self.club,
            application_start_time=self.now - datetime.timedelta(days=10),
            application_end_time=self.closed_app.application_end_time,
            result_release_time=self.now + datetime.timedelta(days=5),
        )
        for application in (self.active_app, self.closed_app, tied_app):
            ApplicationSubmission.objects.create(
                user=self.user, application=application, committee=None
            )
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(
            [item["id"] for item in self._results(resp)],
            [self.active_app.id, self.closed_app.id, tied_app.id],
        )

    def test_blank_name_falls_back_to_club_name(self):
        blank_name_app = ClubApplication.objects.create(
            name="",
            club=self.club,
            application_start_time=self.now - datetime.timedelta(days=1),
            application_end_time=self.now + datetime.timedelta(days=7),
            result_release_time=self.now + datetime.timedelta(days=14),
        )
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertEqual(
            self._app(resp, blank_name_app)["name"], "Test Club Application"
        )

    def test_orphaned_submission_excluded(self):
        # Create a submission, then delete the application to orphan it
        orphan_app = ClubApplication.objects.create(
            name="To Be Deleted",
            club=self.club,
            application_start_time=self.now - datetime.timedelta(days=5),
            application_end_time=self.now - datetime.timedelta(days=1),
            result_release_time=self.now + datetime.timedelta(days=5),
        )
        ApplicationSubmission.objects.create(
            user=self.user, application=orphan_app, committee=None
        )
        orphan_app_id = orphan_app.id
        orphan_app.delete()
        self.client.login(username="testuser", password="test")
        resp = self._get()
        self.assertNotIn(orphan_app_id, self._ids(resp))

    # ---- progress -------------------------------------------------------

    def _question(self, app, qtype=ApplicationQuestion.FREE_RESPONSE, committee=None):
        question = ApplicationQuestion.objects.create(
            application=app,
            question_type=qtype,
            prompt="Why?",
            committee_question=committee is not None,
        )
        if committee is not None:
            question.committees.add(committee)
        return question

    def test_progress_counts_answered_over_answerable(self):
        Favorite.objects.create(person=self.user, club=self.club)
        q1 = self._question(self.active_app)
        self._question(self.active_app)
        self._question(self.active_app)
        submission = ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app
        )
        ApplicationQuestionResponse.objects.create(
            question=q1, submission=submission, text="because"
        )

        self.client.login(username="testuser", password="test")
        sub = self._app(self._get(), self.active_app)["submissions"][0]
        self.assertEqual(sub["questions_answered"], 1)
        self.assertEqual(sub["questions_total"], 3)

    def test_progress_excludes_info_text_questions(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self._question(self.active_app)
        self._question(self.active_app, qtype=ApplicationQuestion.INFO_TEXT)
        ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app
        )

        self.client.login(username="testuser", password="test")
        sub = self._app(self._get(), self.active_app)["submissions"][0]
        self.assertEqual(sub["questions_total"], 1)

    def test_progress_counts_only_own_committee_questions(self):
        Favorite.objects.create(person=self.user, club=self.club)
        writing = ApplicationCommittee.objects.create(
            application=self.active_app, name="Writing"
        )
        editing = ApplicationCommittee.objects.create(
            application=self.active_app, name="Editing"
        )
        self._question(self.active_app)  # applies to everyone
        self._question(self.active_app, committee=writing)
        self._question(self.active_app, committee=editing)
        ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app, committee=writing
        )

        self.client.login(username="testuser", password="test")
        sub = self._app(self._get(), self.active_app)["submissions"][0]
        self.assertEqual(sub["committee"], "Writing")
        self.assertEqual(sub["questions_total"], 2)

    def test_progress_excludes_committee_questions_for_null_committee(self):
        Favorite.objects.create(person=self.user, club=self.club)
        writing = ApplicationCommittee.objects.create(
            application=self.active_app, name="Writing"
        )
        self._question(self.active_app)
        self._question(self.active_app, committee=writing)
        ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app
        )

        self.client.login(username="testuser", password="test")
        sub = self._app(self._get(), self.active_app)["submissions"][0]
        self.assertEqual(sub["questions_total"], 1)

    def test_progress_zero_when_application_has_no_questions(self):
        Favorite.objects.create(person=self.user, club=self.club)
        ApplicationSubmission.objects.create(
            user=self.user, application=self.active_app
        )

        self.client.login(username="testuser", password="test")
        sub = self._app(self._get(), self.active_app)["submissions"][0]
        self.assertEqual(sub["questions_answered"], 0)
        self.assertEqual(sub["questions_total"], 0)

    def test_application_link_format(self):
        Favorite.objects.create(person=self.user, club=self.club)
        self.client.login(username="testuser", password="test")
        resp = self._get()
        expected = f"/club/{self.club.code}/application/{self.active_app.id}/"
        self.assertEqual(self._app(resp, self.active_app)["application_link"], expected)


class UserQuestionResponsesTestCase(TestCase):
    """
    Tests for GET /api/users/questions

    A response belongs to a submission and a user may hold one submission per
    committee, so the lookup has to name the committee. Without it the endpoint
    answered with whichever submission came first, prefilling the application
    form with a different committee's answers.
    """

    def setUp(self):
        self.client = Client()
        self.user = get_user_model().objects.create_user(
            username="testuser", password="test", email="test@example.com"
        )
        self.url = "/api/users/questions/"

        now = timezone.now()
        self.club = Club.objects.create(code="test-club", name="Test Club", active=True)
        self.application = ClubApplication.objects.create(
            name="App",
            club=self.club,
            application_start_time=now - datetime.timedelta(days=1),
            application_end_time=now + datetime.timedelta(days=7),
            result_release_time=now + datetime.timedelta(days=14),
        )
        self.alpha = ApplicationCommittee.objects.create(
            name="Alpha", application=self.application
        )
        self.beta = ApplicationCommittee.objects.create(
            name="Beta", application=self.application
        )

        # a shared question: it names no committee, so every committee's
        # submission carries its own answer to it
        self.question = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Why this club?",
            word_limit=100,
            application=self.application,
        )

        self.answers = {}
        for committee in (self.alpha, self.beta):
            submission = ApplicationSubmission.objects.create(
                user=self.user, application=self.application, committee=committee
            )
            self.answers[committee.name] = ApplicationQuestionResponse.objects.create(
                question=self.question, submission=submission, text=committee.name
            )

        self.client.login(username="testuser", password="test")

    def test_committee_selects_that_committees_answer(self):
        for name in ("Alpha", "Beta"):
            resp = self.client.get(
                self.url, {"question_id": self.question.id, "committee": name}
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["text"], name)

    def test_no_committee_does_not_leak_a_committees_answer(self):
        """Both answers belong to a committee, so neither is the right prefill."""
        resp = self.client.get(self.url, {"question_id": self.question.id})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [])

    def test_committeeless_submission_is_found_without_a_committee(self):
        other = ClubApplication.objects.create(
            name="No Committees",
            club=self.club,
            application_start_time=timezone.now() - datetime.timedelta(days=1),
            application_end_time=timezone.now() + datetime.timedelta(days=7),
            result_release_time=timezone.now() + datetime.timedelta(days=14),
        )
        question = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Tell us about yourself",
            word_limit=100,
            application=other,
        )
        submission = ApplicationSubmission.objects.create(
            user=self.user, application=other, committee=None
        )
        ApplicationQuestionResponse.objects.create(
            question=question, submission=submission, text="hello"
        )

        resp = self.client.get(self.url, {"question_id": question.id})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["text"], "hello")

    def test_bulk_returns_one_entry_per_question(self):
        second = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="What else?",
            word_limit=100,
            application=self.application,
        )
        ApplicationQuestionResponse.objects.create(
            question=second,
            submission=self.answers["Alpha"].submission,
            text="second answer",
        )

        resp = self.client.get(
            self.url,
            {
                "question_ids": f"{self.question.id},{second.id}",
                "committee": "Alpha",
            },
        )
        self.assertEqual(resp.status_code, 200)
        by_question = {item["question"]["id"]: item["text"] for item in resp.json()}
        self.assertEqual(
            by_question, {self.question.id: "Alpha", second.id: "second answer"}
        )

    def test_another_users_answers_are_never_returned(self):
        stranger = get_user_model().objects.create_user(
            username="stranger", password="test", email="stranger@example.com"
        )
        self.client.force_login(stranger)
        resp = self.client.get(
            self.url, {"question_id": self.question.id, "committee": "Alpha"}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [])


class QuestionResponseSubmissionTestCase(TestCase):
    """
    Tests for POST /api/users/question_response

    This endpoint used to trust the payload heavily enough to crash on it: a
    nonexistent question id, a question id from a different application, or a
    per-question payload missing entirely would all 500 rather than 400.
    """

    def setUp(self):
        self.client = Client()
        self.user = get_user_model().objects.create_user(
            username="testuser", password="test", email="test@example.com"
        )
        profile = self.user.profile
        profile.graduation_year = timezone.now().year + 1
        profile.school.add(School.objects.create(name="Test School", is_graduate=False))
        profile.major.add(Major.objects.create(name="Test Major"))
        profile.save()
        self.client.login(username="testuser", password="test")

        now = timezone.now()
        self.club = Club.objects.create(code="test-club", name="Test Club", active=True)
        self.application = ClubApplication.objects.create(
            name="App",
            club=self.club,
            application_start_time=now - datetime.timedelta(days=1),
            application_end_time=now + datetime.timedelta(days=7),
            result_release_time=now + datetime.timedelta(days=14),
        )
        self.question = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Why this club?",
            word_limit=100,
            application=self.application,
        )
        self.url = reverse("users-question-response")

    def _post(self, body):
        return self.client.post(self.url, body, content_type="application/json")

    def test_valid_submission_still_succeeds(self):
        resp = self._post(
            {
                "questionIds": [str(self.question.id)],
                "committee": None,
                str(self.question.id): {"text": "Because"},
            }
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(
            ApplicationQuestionResponse.objects.filter(question=self.question).exists()
        )

    def test_nonexistent_first_question_returns_400_not_500(self):
        resp = self._post({"questionIds": ["999999"], "committee": None})
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertFalse(resp.data["success"])
        self.assertNotEqual(resp.data.get("reason"), "incomplete_profile")

    def test_question_from_another_application_returns_400(self):
        other_club = Club.objects.create(code="other-club", name="Other Club")
        other_application = ClubApplication.objects.create(
            name="Other App",
            club=other_club,
            application_start_time=self.application.application_start_time,
            application_end_time=self.application.application_end_time,
            result_release_time=self.application.result_release_time,
        )
        other_question = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Unrelated",
            application=other_application,
        )
        resp = self._post(
            {
                "questionIds": [str(self.question.id), str(other_question.id)],
                "committee": None,
                str(self.question.id): {"text": "Because"},
                str(other_question.id): {"text": "Sneaking in"},
            }
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertNotEqual(resp.data.get("reason"), "incomplete_profile")
        self.assertFalse(
            ApplicationQuestionResponse.objects.filter(question=other_question).exists()
        )

    def test_missing_per_question_payload_is_skipped_not_500(self):
        # questionIds names the question, but its own entry is absent from
        # the body -- e.g. a client that dropped a field rather than sent ""
        resp = self._post({"questionIds": [str(self.question.id)], "committee": None})
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(
            ApplicationQuestionResponse.objects.filter(question=self.question).exists()
        )

    def test_unknown_committee_name_returns_400(self):
        resp = self._post(
            {
                "questionIds": [str(self.question.id)],
                "committee": "Does Not Exist",
                str(self.question.id): {"text": "Because"},
            }
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertNotEqual(resp.data.get("reason"), "incomplete_profile")
        self.assertFalse(
            ApplicationQuestionResponse.objects.filter(question=self.question).exists()
        )


class CloneTestCase(TestCase):
    """
    Cloning is used both for a club officer manually duplicating an
    application and for the Wharton Council cycle creation flow reusing the
    previous cycle's application. django-clone does not copy
    ApplicationQuestion.committees (a many-to-many field) on its own, and
    renames cloned committees with "copy N" suffixes to satisfy the
    (application, name) unique constraint, so ClubApplication.make_clone
    repairs both before handing the clone back.
    """

    def setUp(self):
        self.club = Club.objects.create(code="club-a", name="Club A")

        now = timezone.now()
        self.app = ClubApplication.objects.create(
            name="Original App",
            club=self.club,
            application_start_time=now + timezone.timedelta(days=1),
            application_end_time=now + timezone.timedelta(days=2),
            result_release_time=now + timezone.timedelta(days=3),
        )

        self.design = ApplicationCommittee.objects.create(
            application=self.app, name="Design"
        )
        self.engineering = ApplicationCommittee.objects.create(
            application=self.app, name="Engineering"
        )

        self.shared_question = ApplicationQuestion.objects.create(
            application=self.app, prompt="Shared question", committee_question=False
        )

        self.design_question = ApplicationQuestion.objects.create(
            application=self.app,
            prompt="Design-only question",
            committee_question=True,
        )
        self.design_question.committees.add(self.design)

        self.multi_committee_question = ApplicationQuestion.objects.create(
            application=self.app,
            prompt="Design and Engineering question",
            committee_question=True,
        )
        self.multi_committee_question.committees.add(self.design, self.engineering)

        self.mc_question = ApplicationQuestion.objects.create(
            application=self.app,
            prompt="Multiple choice question",
            question_type=ApplicationQuestion.MULTIPLE_CHOICE,
        )
        self.choice_a = ApplicationMultipleChoice.objects.create(
            question=self.mc_question, value="Choice A"
        )
        self.choice_b = ApplicationMultipleChoice.objects.create(
            question=self.mc_question, value="Choice B"
        )

        self.user = get_user_model().objects.create_user(
            username="alice", email="alice@example.com", password="test"
        )
        self.submission = ApplicationSubmission.objects.create(
            user=self.user, application=self.app, committee=self.design
        )
        ApplicationQuestionResponse.objects.create(
            question=self.design_question,
            submission=self.submission,
            text="an answer",
        )
        ApplicationExtension.objects.create(
            user=self.user,
            application=self.app,
            end_time=now + timezone.timedelta(days=5),
        )

    def clone_and_fix(self):
        clone = self.app.make_clone()
        clone.save()
        return clone

    def test_committee_questions_are_relinked_to_clones_own_committees(self):
        clone = self.clone_and_fix()

        clone_committees_by_name = {c.name: c for c in clone.committees.all()}
        self.assertEqual(set(clone_committees_by_name), {"Design", "Engineering"})

        clone_design_question = clone.questions.get(prompt="Design-only question")
        self.assertEqual(
            list(clone_design_question.committees.values_list("name", flat=True)),
            ["Design"],
        )
        # the clone's question must point at the clone's own committee, not
        # the source application's
        self.assertEqual(
            clone_design_question.committees.get().pk,
            clone_committees_by_name["Design"].pk,
        )

        clone_multi_question = clone.questions.get(
            prompt="Design and Engineering question"
        )
        self.assertEqual(
            set(clone_multi_question.committees.values_list("name", flat=True)),
            {"Design", "Engineering"},
        )

        clone_shared_question = clone.questions.get(prompt="Shared question")
        self.assertEqual(clone_shared_question.committees.count(), 0)

    def test_clone_committees_do_not_get_copy_suffix(self):
        clone = self.clone_and_fix()
        names = set(clone.committees.values_list("name", flat=True))
        self.assertEqual(names, {"Design", "Engineering"})

    def test_source_application_is_not_mutated_by_cloning(self):
        self.clone_and_fix()

        self.assertEqual(
            set(self.app.committees.values_list("name", flat=True)),
            {"Design", "Engineering"},
        )
        self.assertEqual(
            list(self.design_question.committees.values_list("name", flat=True)),
            ["Design"],
        )

    def test_multiple_choice_options_are_cloned(self):
        clone = self.clone_and_fix()

        clone_mc_question = clone.questions.get(prompt="Multiple choice question")
        self.assertEqual(
            set(clone_mc_question.multiple_choice.values_list("value", flat=True)),
            {"Choice A", "Choice B"},
        )
        # cloned choices must be new rows, not shared with the source question
        self.assertFalse(
            clone_mc_question.multiple_choice.filter(
                pk__in=self.mc_question.multiple_choice.values_list("pk", flat=True)
            ).exists()
        )

    def test_cloning_a_clone_keeps_committee_links(self):
        """
        The Wharton cycle flow clones the most recent application every cycle,
        which means it clones the previous clone. A broken lineage would stay
        broken, so verify links survive a second generation.
        """
        clone = self.clone_and_fix()
        second = clone.make_clone()
        second.save()

        self.assertEqual(
            set(second.committees.values_list("name", flat=True)),
            {"Design", "Engineering"},
        )

        second_design_question = second.questions.get(prompt="Design-only question")
        self.assertEqual(
            list(second_design_question.committees.values_list("name", flat=True)),
            ["Design"],
        )
        for committee in second_design_question.committees.all():
            self.assertEqual(committee.application_id, second.pk)

        second_multi_question = second.questions.get(
            prompt="Design and Engineering question"
        )
        self.assertEqual(
            set(second_multi_question.committees.values_list("name", flat=True)),
            {"Design", "Engineering"},
        )

    def test_source_committees_with_copy_suffixes_still_match(self):
        """
        Applications cloned before normalize_committees existed kept "copy N"
        in their stored committee names. Cloning one of those strips the suffix
        on the clone, so the two sides only line up on the base name.
        """
        legacy_app = ClubApplication.objects.create(
            name="Legacy App",
            club=self.club,
            application_start_time=timezone.now() + timezone.timedelta(days=1),
            application_end_time=timezone.now() + timezone.timedelta(days=2),
            result_release_time=timezone.now() + timezone.timedelta(days=3),
        )
        legacy_committee = ApplicationCommittee.objects.create(
            application=legacy_app, name="Design copy 1"
        )
        legacy_question = ApplicationQuestion.objects.create(
            application=legacy_app, prompt="Legacy question", committee_question=True
        )
        legacy_question.committees.add(legacy_committee)

        clone = legacy_app.make_clone()
        clone.save()

        self.assertEqual(
            list(clone.committees.values_list("name", flat=True)), ["Design"]
        )
        cloned_question = clone.questions.get(prompt="Legacy question")
        self.assertEqual(
            list(cloned_question.committees.values_list("name", flat=True)), ["Design"]
        )
        self.assertEqual(cloned_question.committees.get().application_id, clone.pk)

    def test_submissions_extensions_and_responses_are_not_cloned(self):
        clone = self.clone_and_fix()

        self.assertEqual(clone.submissions.count(), 0)
        self.assertEqual(clone.extensions.count(), 0)
        for question in clone.questions.all():
            self.assertEqual(question.responses.count(), 0)


class ApplicationNestedRouteScopingTestCase(TestCase):
    """
    Routes under /api/clubs/{club_code}/applications/{application_pk}/ check the
    user's role in the club named by `club_code`. The application in the URL (and
    any submission or question ids in the body) must belong to that club too.
    Otherwise an officer of any club, including one they just created, can read
    and change another club's applicants by id.
    """

    def setUp(self):
        cache.clear()
        self.client = Client()
        now = timezone.now()

        self.attacker = get_user_model().objects.create_user(
            username="attacker", password="test", email="attacker@example.com"
        )
        self.victim_officer = get_user_model().objects.create_user(
            username="victimofficer", password="test", email="officer@example.com"
        )
        self.applicant = get_user_model().objects.create_user(
            username="applicant", password="test", email="applicant@example.com"
        )

        self.club_a = Club.objects.create(code="club-a", name="Club A", active=True)
        self.club_b = Club.objects.create(code="club-b", name="Club B", active=True)
        Membership.objects.create(
            person=self.attacker, club=self.club_a, role=Membership.ROLE_OWNER
        )
        Membership.objects.create(
            person=self.victim_officer, club=self.club_b, role=Membership.ROLE_OFFICER
        )

        def make_app(club):
            return ClubApplication.objects.create(
                name=f"{club.name} App",
                club=club,
                application_start_time=now - datetime.timedelta(days=1),
                application_end_time=now + datetime.timedelta(days=7),
                result_release_time=now + datetime.timedelta(days=14),
            )

        self.app_a = make_app(self.club_a)
        self.app_b = make_app(self.club_b)
        self.submission_b = ApplicationSubmission.objects.create(
            user=self.applicant, application=self.app_b, reason="original"
        )
        self.question_b1 = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Q1",
            application=self.app_b,
            precedence=0,
        )
        self.question_b2 = ApplicationQuestion.objects.create(
            question_type=ApplicationQuestion.FREE_RESPONSE,
            prompt="Q2",
            application=self.app_b,
            precedence=1,
        )
        ApplicationExtension.objects.create(
            user=self.applicant,
            application=self.app_b,
            end_time=now + datetime.timedelta(days=10),
        )

    def cross_url(self, suffix):
        """Attacker's club code paired with Club B's application id."""
        return f"/api/clubs/club-a/applications/{self.app_b.id}/{suffix}"

    def test_cross_club_submission_reads_return_404(self):
        self.client.login(username="attacker", password="test")
        for suffix in ("submissions/", "submissions/export/", "extensions/"):
            with self.subTest(suffix=suffix):
                resp = self.client.get(self.cross_url(suffix))
                self.assertEqual(resp.status_code, 404, resp.content)
                self.assertNotIn(b"applicant@example.com", resp.content)

    def test_cross_club_submission_list_ignores_cached_data(self):
        # Club B's officer loads the list first, which fills the cache
        self.client.login(username="victimofficer", password="test")
        resp = self.client.get(
            f"/api/clubs/club-b/applications/{self.app_b.id}/submissions/"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 1)

        self.client.login(username="attacker", password="test")
        resp = self.client.get(self.cross_url("submissions/"))
        self.assertEqual(resp.status_code, 404)

    def test_cross_club_status_and_reason_writes_return_404(self):
        self.client.login(username="attacker", password="test")
        resp = self.client.post(
            self.cross_url("submissions/status/"),
            {"submissions": [self.submission_b.pk], "status": 4},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)
        resp = self.client.post(
            self.cross_url("submissions/reason/"),
            {"submissions": [{"id": self.submission_b.pk, "reason": "pwned"}]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)

        self.submission_b.refresh_from_db()
        self.assertEqual(self.submission_b.status, ApplicationSubmission.PENDING)
        self.assertEqual(self.submission_b.reason, "original")

    def test_foreign_submission_pks_ignored_on_own_application(self):
        """Body-supplied submission ids are scoped to the application in the URL."""
        self.client.login(username="attacker", password="test")
        own = f"/api/clubs/club-a/applications/{self.app_a.id}/submissions/"
        self.client.post(
            own + "status/",
            {"submissions": [self.submission_b.pk], "status": 4},
            content_type="application/json",
        )
        self.client.post(
            own + "reason/",
            {"submissions": [{"id": self.submission_b.pk, "reason": "pwned"}]},
            content_type="application/json",
        )
        self.submission_b.refresh_from_db()
        self.assertEqual(self.submission_b.status, ApplicationSubmission.PENDING)
        self.assertEqual(self.submission_b.reason, "original")

    def test_exportall_requires_wharton_council_officer(self):
        self.client.login(username="attacker", password="test")
        resp = self.client.get(
            f"/api/clubs/club-a/applications/{self.app_a.id}/submissions/exportall/"
        )
        self.assertEqual(resp.status_code, 403)

    def test_cross_club_question_writes_return_404(self):
        self.client.login(username="attacker", password="test")
        resp = self.client.patch(
            self.cross_url(f"questions/{self.question_b1.id}/"),
            {"prompt": "pwned"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)
        resp = self.client.post(
            self.cross_url("questions/precedence/"),
            {"precedence": [self.question_b2.id, self.question_b1.id]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)

        self.question_b1.refresh_from_db()
        self.assertEqual(self.question_b1.prompt, "Q1")
        self.assertEqual(self.question_b1.precedence, 0)

    def test_precedence_requires_officer(self):
        url = f"/api/clubs/club-b/applications/{self.app_b.id}/questions/precedence/"
        body = {"precedence": [self.question_b2.id, self.question_b1.id]}
        for username in (None, "attacker"):
            with self.subTest(user=username):
                self.client.logout()
                if username:
                    self.client.login(username=username, password="test")
                resp = self.client.post(url, body, content_type="application/json")
                self.assertIn(resp.status_code, (401, 403))
        self.question_b1.refresh_from_db()
        self.assertEqual(self.question_b1.precedence, 0)

    def test_send_emails_requires_officer(self):
        self.client.login(username="attacker", password="test")
        resp = self.client.post(
            f"/api/clubs/club-b/applications/{self.app_b.id}/send_emails/",
            {"email_type": {"id": "acceptance"}, "dry_run": True},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_cached_application_not_served_under_another_club(self):
        resp = self.client.get(f"/api/clubs/club-b/applications/{self.app_b.id}/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(f"/api/clubs/club-a/applications/{self.app_b.id}/")
        self.assertEqual(resp.status_code, 404)

    def test_owning_club_officer_still_has_access(self):
        self.client.login(username="victimofficer", password="test")
        base = f"/api/clubs/club-b/applications/{self.app_b.id}/"
        resp = self.client.get(base + "submissions/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()[0]["email"], "applicant@example.com")

        resp = self.client.post(
            base + "submissions/status/",
            {"submissions": [self.submission_b.pk], "status": 4},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            base + "submissions/reason/",
            {"submissions": [{"id": self.submission_b.pk, "reason": "great fit"}]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            base + "questions/precedence/",
            {"precedence": [self.question_b2.id, self.question_b1.id]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(self.client.get(base + "extensions/").json()), 1)

        self.submission_b.refresh_from_db()
        self.assertEqual(self.submission_b.status, ApplicationSubmission.ACCEPTED)
        self.assertEqual(self.submission_b.reason, "great fit")
        self.question_b1.refresh_from_db()
        self.assertEqual(self.question_b1.precedence, 1)

    def test_applicant_can_load_questions_logged_out(self):
        """The public application form loads questions without logging in."""
        resp = self.client.get(
            f"/api/clubs/club-b/applications/{self.app_b.id}/questions/"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([q["prompt"] for q in resp.json()], ["Q1", "Q2"])

    def test_owning_club_officer_can_export_csv(self):
        self.client.login(username="victimofficer", password="test")
        resp = self.client.get(
            f"/api/clubs/club-b/applications/{self.app_b.id}/submissions/export/"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"applicant@example.com", resp.content)

    def test_wharton_council_officer_can_exportall(self):
        cycle = ApplicationCycle.objects.create(name="Fall")
        self.app_b.application_cycle = cycle
        self.app_b.is_wharton_council = True
        self.app_b.save()

        council = Club.objects.create(
            code="wharton-council", name="Wharton Council", active=True
        )
        wc_officer = get_user_model().objects.create_user(
            username="wcofficer", password="test", email="wc@example.com"
        )
        Membership.objects.create(
            person=wc_officer, club=council, role=Membership.ROLE_OFFICER
        )

        url = f"/api/clubs/club-b/applications/{self.app_b.id}/submissions/exportall/"
        self.client.login(username="wcofficer", password="test")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        rows = json.loads(resp.json())
        self.assertEqual([r["id"] for r in rows], [self.submission_b.id])

        # an officer of the application's own club is not a council officer
        self.client.login(username="victimofficer", password="test")
        self.assertEqual(self.client.get(url).status_code, 403)
