namespace Keeper.Core.Models;

public sealed class BriefingAckDto
{
    public string UserId { get; set; } = string.Empty;
    public string LastCheckedAt { get; set; } = string.Empty;
}

public sealed class WatchedItemDto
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

public sealed class ReminderDto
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
