"""Official in-memory test doubles for Jobgers services (`SVC-001`..`SVC-007`)."""

from contracts.fakes.discovery_fake import (
    DiscoveryFake,
    DiscoveryRunStatus,
    DiscoverySourceProgress,
    FetchRun,
    IncomingRawJob,
    JobListing,
    JobSource,
    PaginatedJobs,
)
from contracts.fakes.email_sync_fake import (
    EmailCheckSummary,
    EmailConnection,
    EmailScanEvent,
    EmailSyncFake,
    IncomingEmailInput,
    PaginatedEmailEvents,
)
from contracts.fakes.notification_fake import (
    Notification,
    NotificationFake,
    NotificationListResponse,
)
from contracts.fakes.outreach_fake import OutreachDraft, OutreachFake, PublicContact
from contracts.fakes.pack_fake import ApplicationPack, PackFake
from contracts.fakes.profile_fake import (
    ClearAllResponse,
    MasterProfile,
    PreferredLocations,
    ProfileFake,
    ProfileResponse,
    ProfileUpdate,
    ResumeBullet,
    create_seeded_master_profile,
    create_seeded_resume_bullets,
)
from contracts.fakes.tracker_fake import (
    InsightsResponse,
    PaginatedApplications,
    TimelineEntry,
    TrackedApplication,
    TrackerFake,
)

__all__ = [
    "ApplicationPack",
    "ClearAllResponse",
    "DiscoveryFake",
    "DiscoveryRunStatus",
    "DiscoverySourceProgress",
    "EmailCheckSummary",
    "EmailConnection",
    "EmailScanEvent",
    "EmailSyncFake",
    "FetchRun",
    "IncomingEmailInput",
    "IncomingRawJob",
    "InsightsResponse",
    "JobListing",
    "JobSource",
    "MasterProfile",
    "Notification",
    "NotificationFake",
    "NotificationListResponse",
    "OutreachDraft",
    "OutreachFake",
    "PackFake",
    "PaginatedApplications",
    "PaginatedEmailEvents",
    "PaginatedJobs",
    "PreferredLocations",
    "ProfileFake",
    "ProfileResponse",
    "ProfileUpdate",
    "PublicContact",
    "ResumeBullet",
    "TimelineEntry",
    "TrackedApplication",
    "TrackerFake",
    "create_seeded_master_profile",
    "create_seeded_resume_bullets",
]
