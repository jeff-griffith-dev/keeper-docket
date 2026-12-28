namespace Keeper.Core.Models;

/// <summary>
/// Matches src/core/prompts/whats_new.v1.schema.json.
/// </summary>
public sealed class WhatsNewBriefingDto
{
    public string SchemaVersion { get; set; } = "1.0";
    public string GeneratedAt { get; set; } = string.Empty;
    public string Today { get; set; } = string.Empty;
    public BriefingUserDto User { get; set; } = new();
    public string? LastCheckedAt { get; set; }
    public BriefingSummaryDto Summary { get; set; } = new();
    public List<WhatsNewEventDto> WhatsNew { get; set; } = [];
    public BriefingRemindersDto Reminders { get; set; } = new();
    public List<PendingProposalSummaryDto> PendingProposals { get; set; } = [];
    public BriefingItemBucketsDto MyItems { get; set; } = new();
    public List<WatchedBriefingItemDto> Watching { get; set; } = [];
}

public sealed class BriefingUserDto
{
    public string Id { get; set; } = string.Empty;
    public string DisplayName { get; set; } = string.Empty;
    public string? Email { get; set; }
}

public sealed class BriefingSummaryDto
{
    public int NewCount { get; set; }
    public int OverdueCount { get; set; }
    public int DueTodayCount { get; set; }
    public int DueThisWeekCount { get; set; }
    public int OpenCount { get; set; }
    public int InAbsentiaCount { get; set; }
    public int PendingProposalCount { get; set; }
    public int DueReminderCount { get; set; }
    public int WatchedCount { get; set; }
}

public sealed class WhatsNewEventDto
{
    public string Kind { get; set; } = string.Empty;
    public string Timestamp { get; set; } = string.Empty;
    public string Summary { get; set; } = string.Empty;
    public string? Detail { get; set; }
    public string? ActionItemId { get; set; }
    public string? ProposalId { get; set; }
    public string? MinutesId { get; set; }
    public string? SeriesName { get; set; }
}

public sealed class BriefingRemindersDto
{
    public List<EnrichedReminderDto> DueNow { get; set; } = [];
    public List<EnrichedReminderDto> Upcoming { get; set; } = [];
}

public sealed class EnrichedReminderDto
{
    public string Id { get; set; } = string.Empty;
    public string UserId { get; set; } = string.Empty;
    public string ActionItemId { get; set; } = string.Empty;
    public string RemindOn { get; set; } = string.Empty;
    public string? Note { get; set; }
    public string Status { get; set; } = "active";
    public string CreatedAt { get; set; } = string.Empty;
    public string UpdatedAt { get; set; } = string.Empty;
    public bool IsDue { get; set; }
    public string? ItemTitle { get; set; }
    public string? ItemStatus { get; set; }
    public string? ItemDueDate { get; set; }
    public string? SeriesName { get; set; }
    public string? MinutesId { get; set; }
    public string? OwnerName { get; set; }
}

public sealed class PendingProposalSummaryDto
{
    public string Id { get; set; } = string.Empty;
    public string MeetingName { get; set; } = "Untitled Meeting";
    public string? MeetingDate { get; set; }
    public string SourceChannel { get; set; } = "web";
    public int ItemCount { get; set; }
    public int UnresolvedOwnerCount { get; set; }
    public string CreatedAt { get; set; } = string.Empty;
    public bool IsNew { get; set; }
}

public sealed class BriefingItemBucketsDto
{
    public List<EnrichedOpenItemDto> Overdue { get; set; } = [];
    public List<EnrichedOpenItemDto> DueToday { get; set; } = [];
    public List<EnrichedOpenItemDto> DueThisWeek { get; set; } = [];
    public List<EnrichedOpenItemDto> OnTrack { get; set; } = [];
    public List<EnrichedOpenItemDto> NoDate { get; set; } = [];
}

public sealed class EnrichedOpenItemDto
{
    public string Id { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string ResponsibleId { get; set; } = string.Empty;
    public string ResponsibleName { get; set; } = string.Empty;
    public string? DueDate { get; set; }
    public int Priority { get; set; } = 3;
    public string Status { get; set; } = "Open";
    public bool AssignedInAbsentia { get; set; }
    public bool IsCarriedForward { get; set; }
    public string? SourceActionItemId { get; set; }
    public string? SeriesId { get; set; }
    public string? SeriesName { get; set; }
    public string? MinutesId { get; set; }
    public string? TopicTitle { get; set; }
    public string? CreatedAt { get; set; }
    public string? UpdatedAt { get; set; }
    public string Urgency { get; set; } = "noDate";
    public bool IsNew { get; set; }
    public int NewNotesCount { get; set; }
    public NotePreviewDto? LatestNote { get; set; }
    public List<DocketLabelDto> Labels { get; set; } = [];
    public ReminderDto? ActiveReminder { get; set; }
}

public sealed class WatchedBriefingItemDto
{
    public string ActionItemId { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string Status { get; set; } = "Open";
    public string? OwnerId { get; set; }
    public string OwnerName { get; set; } = string.Empty;
    public string? DueDate { get; set; }
    public int Priority { get; set; } = 3;
    public string Urgency { get; set; } = "noDate";
    public string? SeriesId { get; set; }
    public string? SeriesName { get; set; }
    public string? TopicTitle { get; set; }
    public string? MinutesId { get; set; }
    public string? WatchNote { get; set; }
    public NotePreviewDto? LatestNote { get; set; }
    public bool HasUpdate { get; set; }
    public bool Inaccessible { get; set; }
    public ReminderDto? ActiveReminder { get; set; }
}

public sealed class NotePreviewDto
{
    public string? Id { get; set; }
    public string Text { get; set; } = string.Empty;
    public string? Phase { get; set; }
    public string? AuthorId { get; set; }
    public string AuthorName { get; set; } = "Unknown";
    public string? CreatedAt { get; set; }
}
