namespace Keeper.Core.Models;

public sealed class ProposalDto
{
    public string Id { get; set; } = string.Empty;
    public string Status { get; set; } = "pending_review";
    public string SourceChannel { get; set; } = "web";
    public string? ChannelRef { get; set; }
    public string? SeriesId { get; set; }
    public string? MeetingDate { get; set; }
    public string RawTranscript { get; set; } = string.Empty;
    public ExtractionResult Extraction { get; set; } = new();
    public ProposalReviewDto Review { get; set; } = new();
    public string? CommittedMinutesId { get; set; }
    public CommitResultDto? CommitResult { get; set; }
    public string CreatedAt { get; set; } = string.Empty;
    public string UpdatedAt { get; set; } = string.Empty;
}

public sealed class ProposalReviewDto
{
    public List<ReviewItemDto> Items { get; set; } = [];
}

public sealed class ReviewItemDto
{
    public string Id { get; set; } = string.Empty;
    public bool Accepted { get; set; } = true;
    public string TopicTitle { get; set; } = string.Empty;
    public string TopicType { get; set; } = "Adhoc";
    public string Title { get; set; } = string.Empty;
    public string ResponsibleName { get; set; } = string.Empty;
    public string OwnerType { get; set; } = "role_or_unknown";
    public string? ResponsibleId { get; set; }
    public string? DueDate { get; set; }
    public string? DueDateNote { get; set; }
    public int Priority { get; set; } = 3;
    public bool AbsentHint { get; set; }
    public string EvidenceQuote { get; set; } = string.Empty;
    public string MatchAction { get; set; } = "create_new";
    public string? MatchedActionItemId { get; set; }
    public string? MatchedActionItemTitle { get; set; }
    public string? SourceActionItemId { get; set; }
}

public sealed class CommitResultDto
{
    public string MinutesId { get; set; } = string.Empty;
    public bool CreatedMinutes { get; set; }
    public List<string> CreatedItemIds { get; set; } = [];
    public List<string> UpdatedItemIds { get; set; } = [];
    public List<CommitItemErrorDto> Errors { get; set; } = [];
}

public sealed class CommitItemErrorDto
{
    public string Title { get; set; } = string.Empty;
    public string Error { get; set; } = string.Empty;
}
