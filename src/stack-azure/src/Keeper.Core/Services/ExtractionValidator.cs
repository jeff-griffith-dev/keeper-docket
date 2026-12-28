using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using Keeper.Core.Models;
using Keeper.Core.Serialization;

namespace Keeper.Core.Services;

/// <summary>
/// Validation, date-parsing, and channel-summary helpers matching src/keeper-portable/src/keeper/schema.py
/// and src/core/prompts/extract_commitments.v1.schema.json.
/// </summary>
public static partial class ExtractionValidator
{
    private static readonly HashSet<string> ValidTopicTypes = ["Adhoc", "Recurring"];
    private static readonly HashSet<string> ValidOwnerTypes = ["person", "role_or_unknown"];

    private static readonly string[] DateFormats =
    [
        "yyyy-MM-dd",
        "MMMM d, yyyy",
        "MMMM d yyyy",
        "MMM d, yyyy",
        "MMM d yyyy",
        "MM/dd/yyyy",
        "M/d/yyyy",
        "d MMMM yyyy",
    ];

    [GeneratedRegex(@"^\d{4}-\d{2}-\d{2}$")]
    private static partial Regex IsoDateRegex();

    [GeneratedRegex(@"^\s*Date\s*:\s*(.+?)\s*$", RegexOptions.IgnoreCase | RegexOptions.Multiline)]
    private static partial Regex DateHeaderRegex();

    [GeneratedRegex(@"(\d+)(st|nd|rd|th)\b", RegexOptions.IgnoreCase)]
    private static partial Regex OrdinalSuffixRegex();

    public static bool IsIsoDate(string? value)
    {
        if (string.IsNullOrWhiteSpace(value) || !IsoDateRegex().IsMatch(value))
        {
            return false;
        }
        return DateOnly.TryParseExact(value, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out _);
    }

    public static string? ParseMeetingDateFromTranscript(string transcript)
    {
        if (string.IsNullOrWhiteSpace(transcript))
        {
            return null;
        }

        var match = DateHeaderRegex().Match(transcript);
        if (!match.Success)
        {
            return null;
        }

        var raw = match.Groups[1].Value.Trim();
        var cleaned = OrdinalSuffixRegex().Replace(raw, "$1");

        foreach (var fmt in DateFormats)
        {
            if (DateOnly.TryParseExact(cleaned, fmt, CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsed))
            {
                return parsed.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            }
        }

        return null;
    }

    public static string StripMarkdownFences(string raw)
    {
        var text = (raw ?? string.Empty).Trim();
        if (!text.StartsWith("```", StringComparison.Ordinal))
        {
            return text;
        }

        var lines = text.Replace("\r\n", "\n").Split('\n');
        if (lines.Length >= 2 && lines[^1].Trim().StartsWith("```", StringComparison.Ordinal))
        {
            return string.Join('\n', lines[1..^1]).Trim();
        }
        return string.Join('\n', lines[1..]).Trim();
    }

    /// <summary>
    /// Parse and strictly validate raw LLM JSON against extract_commitments.v1.schema.json rules.
    /// </summary>
    public static ExtractionResult ParseAndValidateJson(string rawResponse)
    {
        var cleaned = StripMarkdownFences(rawResponse);
        JsonDocument doc;
        try
        {
            doc = JsonDocument.Parse(cleaned);
        }
        catch (JsonException ex)
        {
            throw new InvalidOperationException($"Extraction output is not valid JSON: {ex.Message}", ex);
        }

        using (doc)
        {
            ValidateJsonElement(doc.RootElement);
            var parsed = JsonSerializer.Deserialize<ExtractionResult>(cleaned, KeeperJson.Default)
                ?? throw new InvalidOperationException("Failed to deserialize extraction JSON.");
            return Validate(parsed);
        }
    }

    private static void ValidateJsonElement(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            throw new ArgumentException("Extraction must be a JSON object.");
        }

        foreach (var req in new[] { "meeting_name", "meeting_date", "topics" })
        {
            if (!root.TryGetProperty(req, out _))
            {
                throw new ArgumentException($"Extraction missing required field '{req}'.");
            }
        }

        var topicsEl = root.GetProperty("topics");
        if (topicsEl.ValueKind != JsonValueKind.Array)
        {
            throw new ArgumentException("'topics' must be a list.");
        }

        var ti = 0;
        foreach (var topicEl in topicsEl.EnumerateArray())
        {
            if (topicEl.ValueKind != JsonValueKind.Object)
            {
                throw new ArgumentException($"topics[{ti}] must be an object.");
            }
            if (!topicEl.TryGetProperty("action_items", out var itemsEl) || itemsEl.ValueKind != JsonValueKind.Array)
            {
                throw new ArgumentException($"topics[{ti}].action_items must be a list.");
            }

            var ii = 0;
            foreach (var itemEl in itemsEl.EnumerateArray())
            {
                var prefix = $"topics[{ti}].action_items[{ii}]";
                if (itemEl.ValueKind != JsonValueKind.Object)
                {
                    throw new ArgumentException($"{prefix} must be an object.");
                }
                foreach (var reqField in new[] { "title", "responsible_name", "owner_type", "due_date", "priority", "absent_hint", "evidence_quote" })
                {
                    if (!itemEl.TryGetProperty(reqField, out _))
                    {
                        throw new ArgumentException($"{prefix} missing required field '{reqField}'.");
                    }
                }
                if (itemEl.GetProperty("priority").ValueKind != JsonValueKind.Number ||
                    !itemEl.GetProperty("priority").TryGetInt32(out _))
                {
                    throw new ArgumentException($"{prefix}.priority must be an integer 1..5.");
                }
                var absentKind = itemEl.GetProperty("absent_hint").ValueKind;
                if (absentKind is not (JsonValueKind.True or JsonValueKind.False))
                {
                    throw new ArgumentException($"{prefix}.absent_hint must be a boolean.");
                }
                ii++;
            }
            ti++;
        }
    }

    public static ExtractionResult Validate(ExtractionResult? data)
    {
        if (data is null)
        {
            throw new ArgumentException("Extraction must be a JSON object.");
        }

        if (data.MeetingDate is not null && !IsIsoDate(data.MeetingDate))
        {
            throw new ArgumentException($"'meeting_date' must be YYYY-MM-DD or null, got '{data.MeetingDate}'.");
        }

        if (data.Topics is null)
        {
            throw new ArgumentException("'topics' must be a list.");
        }

        for (var ti = 0; ti < data.Topics.Count; ti++)
        {
            var topic = data.Topics[ti] ?? throw new ArgumentException($"topics[{ti}] must be an object.");
            if (string.IsNullOrWhiteSpace(topic.Title))
            {
                throw new ArgumentException($"topics[{ti}].title must be a non-empty string.");
            }
            if (!ValidTopicTypes.Contains(topic.Type))
            {
                throw new ArgumentException($"topics[{ti}].type must be 'Adhoc' or 'Recurring', got '{topic.Type}'.");
            }
            if (topic.ActionItems is null)
            {
                throw new ArgumentException($"topics[{ti}].action_items must be a list.");
            }

            for (var ii = 0; ii < topic.ActionItems.Count; ii++)
            {
                var prefix = $"topics[{ti}].action_items[{ii}]";
                var item = topic.ActionItems[ii] ?? throw new ArgumentException($"{prefix} must be an object.");
                if (string.IsNullOrWhiteSpace(item.Title))
                {
                    throw new ArgumentException($"{prefix}.title must be a non-empty string.");
                }
                if (string.IsNullOrWhiteSpace(item.ResponsibleName))
                {
                    throw new ArgumentException($"{prefix}.responsible_name must be a non-empty string.");
                }
                if (string.IsNullOrWhiteSpace(item.EvidenceQuote))
                {
                    throw new ArgumentException($"{prefix}.evidence_quote must be a non-empty string.");
                }
                if (!ValidOwnerTypes.Contains(item.OwnerType))
                {
                    throw new ArgumentException($"{prefix}.owner_type must be 'person' or 'role_or_unknown', got '{item.OwnerType}'.");
                }
                if (item.DueDate is not null && !IsIsoDate(item.DueDate))
                {
                    throw new ArgumentException($"{prefix}.due_date must be YYYY-MM-DD or null, got '{item.DueDate}'.");
                }
                if (item.Priority is < 1 or > 5)
                {
                    throw new ArgumentException($"{prefix}.priority must be an integer 1..5, got {item.Priority}.");
                }
            }
        }

        return data;
    }

    /// <summary>
    /// Channel-safe summary for Teams / Slack intake (ADR-008: nothing written to Docket yet).
    /// </summary>
    public static string SummarizeStagedProposal(ExtractionResult extraction, string proposalId, string reviewUrl)
    {
        var totalItems = extraction.Topics.Sum(t => t.ActionItems.Count);
        var meetingName = string.IsNullOrWhiteSpace(extraction.MeetingName) ? "this meeting" : extraction.MeetingName;
        var meetingDate = string.IsNullOrWhiteSpace(extraction.MeetingDate) ? "date pending" : extraction.MeetingDate;

        if (totalItems == 0)
        {
            return $"I read the transcript for **{meetingName}** ({meetingDate}) and didn't find any explicit commitments to stage.";
        }

        var unresolved = extraction.Topics
            .SelectMany(t => t.ActionItems)
            .Where(i => i.OwnerType == "role_or_unknown")
            .Select(i => i.ResponsibleName)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .OrderBy(n => n, StringComparer.OrdinalIgnoreCase)
            .ToList();

        var lines = new List<string>
        {
            $"Staged **{totalItems}** commitment(s) from **{meetingName}** ({meetingDate}) for review:",
            string.Empty,
        };

        foreach (var topic in extraction.Topics)
        {
            if (topic.ActionItems.Count == 0) continue;
            lines.Add($"**{topic.Title}** _({topic.Type})_");
            foreach (var item in topic.ActionItems)
            {
                var due = !string.IsNullOrWhiteSpace(item.DueDate) ? $" _(due {item.DueDate})_" : string.Empty;
                var flag = item.OwnerType == "role_or_unknown" ? " ⚠️" : string.Empty;
                lines.Add($"- {item.ResponsibleName}{flag}: {item.Title}{due}");
            }
            lines.Add(string.Empty);
        }

        if (unresolved.Count > 0)
        {
            lines.Add($"⚠️ Owner needs review: {string.Join(", ", unresolved)}");
        }

        var shortId = proposalId.Length >= 8 ? proposalId[..8] : proposalId;
        lines.Add($"_Nothing has been written to Docket yet. Review and confirm in Keeper: {reviewUrl} (Proposal `{shortId}`)_");
        return string.Join("\n", lines);
    }
}
