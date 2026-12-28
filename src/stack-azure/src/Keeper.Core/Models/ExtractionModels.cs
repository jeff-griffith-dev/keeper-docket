using System.Text.Json.Serialization;

namespace Keeper.Core.Models;

/// <summary>
/// Matches src/core/prompts/extract_commitments.v1.schema.json (snake_case).
/// </summary>
public sealed class ExtractionResult
{
    [JsonPropertyName("meeting_name")]
    public string? MeetingName { get; set; }

    [JsonPropertyName("meeting_date")]
    public string? MeetingDate { get; set; }

    [JsonPropertyName("topics")]
    public List<ExtractedTopic> Topics { get; set; } = [];
}

public sealed class ExtractedTopic
{
    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("type")]
    public string Type { get; set; } = "Adhoc";

    [JsonPropertyName("action_items")]
    public List<ExtractedActionItem> ActionItems { get; set; } = [];
}

public sealed class ExtractedActionItem
{
    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("responsible_name")]
    public string ResponsibleName { get; set; } = string.Empty;

    [JsonPropertyName("owner_type")]
    public string OwnerType { get; set; } = "role_or_unknown";

    [JsonPropertyName("due_date")]
    public string? DueDate { get; set; }

    [JsonPropertyName("due_date_note")]
    public string? DueDateNote { get; set; }

    [JsonPropertyName("priority")]
    public int Priority { get; set; } = 3;

    [JsonPropertyName("absent_hint")]
    public bool AbsentHint { get; set; }

    [JsonPropertyName("evidence_quote")]
    public string EvidenceQuote { get; set; } = string.Empty;
}
