namespace Keeper.Infrastructure.Persistence;

public sealed class ProposalEntity
{
    public string Id { get; set; } = string.Empty;
    public string Status { get; set; } = "pending_review";
    public string SourceChannel { get; set; } = "web";
    public string? ChannelRef { get; set; }
    public string? SeriesId { get; set; }
    public string? MeetingDate { get; set; }
    public string RawTranscript { get; set; } = string.Empty;
    public string ExtractionJson { get; set; } = "{}";
    public string ReviewJson { get; set; } = "{\"items\":[]}";
    public string? CommittedMinutesId { get; set; }
    public string? CommitResultJson { get; set; }
    public string CreatedAt { get; set; } = string.Empty;
    public string UpdatedAt { get; set; } = string.Empty;
}

public sealed class UserBriefingStateEntity
{
    public string UserId { get; set; } = string.Empty;
    public string? LastCheckedAt { get; set; }
    public string UpdatedAt { get; set; } = string.Empty;
}

public sealed class WatchedItemEntity
{
    public string UserId { get; set; } = string.Empty;
    public string ActionItemId { get; set; } = string.Empty;
    public string? Note { get; set; }
    public string? LastKnownStatus { get; set; }
    public string? SeriesId { get; set; }
    public string? SeriesName { get; set; }
    public string? MinutesId { get; set; }
    public string? TopicTitle { get; set; }
    public string CreatedAt { get; set; } = string.Empty;
    public string UpdatedAt { get; set; } = string.Empty;
}

public sealed class ReminderEntity
{
    public string Id { get; set; } = string.Empty;
    public string UserId { get; set; } = string.Empty;
    public string ActionItemId { get; set; } = string.Empty;
    public string RemindOn { get; set; } = string.Empty;
    public string? Note { get; set; }
    public string Status { get; set; } = "active";
    public string CreatedAt { get; set; } = string.Empty;
    public string UpdatedAt { get; set; } = string.Empty;
}
