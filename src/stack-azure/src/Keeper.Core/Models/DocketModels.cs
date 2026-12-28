namespace Keeper.Core.Models;

public sealed class DocketUserDto
{
    public string Id { get; set; } = string.Empty;
    public string DisplayName { get; set; } = string.Empty;
    public string? Email { get; set; }
    public string? ExternalId { get; set; }
}

public sealed class DocketSeriesDto
{
    public string Id { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string? Project { get; set; }
    public string Status { get; set; } = "Active";
}

public sealed class DocketMinutesSummaryDto
{
    public string Id { get; set; } = string.Empty;
    public string SeriesId { get; set; } = string.Empty;
    public string? ScheduledFor { get; set; }
    public string Status { get; set; } = "Draft";
}

public sealed class DocketMinutesDetailDto
{
    public string Id { get; set; } = string.Empty;
    public string SeriesId { get; set; } = string.Empty;
    public string? ScheduledFor { get; set; }
    public string Status { get; set; } = "Draft";
    public List<DocketTopicDto> Topics { get; set; } = [];
}

public sealed class DocketTopicDto
{
    public string Id { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string Type { get; set; } = "Adhoc";
    public List<DocketActionItemDto> ActionItems { get; set; } = [];
}

public sealed class DocketActionItemDto
{
    public string Id { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string? ResponsibleId { get; set; }
    public string? DueDate { get; set; }
    public int Priority { get; set; } = 3;
    public string Status { get; set; } = "Open";
    public bool AssignedInAbsentia { get; set; }
    public string? SourceActionItemId { get; set; }
    public string? CreatedAt { get; set; }
    public string? UpdatedAt { get; set; }
    public List<DocketNoteDto> Notes { get; set; } = [];
    public List<DocketLabelDto> Labels { get; set; } = [];
}

public sealed class DocketNoteDto
{
    public string Id { get; set; } = string.Empty;
    public string Text { get; set; } = string.Empty;
    public string? Phase { get; set; }
    public string? AuthorId { get; set; }
    public DocketUserDto? Author { get; set; }
    public string? CreatedAt { get; set; }
}

public sealed class DocketLabelDto
{
    public string Id { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string? ColorHex { get; set; }
}

public sealed class DocketOpenItemDto
{
    public string Id { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string ResponsibleId { get; set; } = string.Empty;
    public string? DueDate { get; set; }
    public int Priority { get; set; } = 3;
    public string Status { get; set; } = "Open";
    public bool AssignedInAbsentia { get; set; }
    public string? SeriesId { get; set; }
    public string? SeriesName { get; set; }
    public string? MinutesId { get; set; }
    public string? TopicTitle { get; set; }
    public string? CreatedAt { get; set; }
}

public sealed class DocketHistoryNodeDto
{
    public string Id { get; set; } = string.Empty;
    public string Title { get; set; } = string.Empty;
    public string? Status { get; set; }
    public string? SeriesId { get; set; }
    public string? SeriesName { get; set; }
    public string? MinutesId { get; set; }
    public string? TopicTitle { get; set; }
}

public sealed class CreateActionItemRequest
{
    public string Title { get; set; } = string.Empty;
    public string ResponsibleId { get; set; } = string.Empty;
    public string? DueDate { get; set; }
    public int Priority { get; set; } = 3;
    public bool IsRecurring { get; set; }
    public bool? AssignedInAbsentia { get; set; }
    public string? SourceActionItemId { get; set; }
}

public sealed class UpdateActionItemRequest
{
    public string? Title { get; set; }
    public string? DueDate { get; set; }
    public int? Priority { get; set; }
    public string? Status { get; set; }
}
