using Keeper.Core.Models;

namespace Keeper.Core.Services;

/// <summary>
/// Builds reviewer-editable proposal items with non-binding suggestions for
/// user resolution and Draft carried-forward item reconciliation (matches reconcile.py).
/// </summary>
public static class ReconcileService
{
    private static readonly HashSet<string> StopWords = new(StringComparer.OrdinalIgnoreCase)
    {
        "the", "a", "an", "and", "or", "to", "with", "for", "of", "in", "on", "by",
        "all", "it", "be", "is", "are", "was", "were", "will", "this", "that", "up",
        "out", "from", "at", "as",
    };

    private static HashSet<string> ExtractKeywords(string text)
    {
        var chars = text.Select(ch => char.IsLetterOrDigit(ch) || char.IsWhiteSpace(ch) ? char.ToLowerInvariant(ch) : ' ').ToArray();
        var cleaned = new string(chars);
        return cleaned
            .Split(' ', StringSplitOptions.RemoveEmptyEntries)
            .Where(w => !StopWords.Contains(w))
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
    }

    public static string? MatchUserSuggestion(
        string responsibleName,
        string ownerType,
        IReadOnlyList<DocketUserDto>? users)
    {
        if (ownerType != "person" || string.IsNullOrWhiteSpace(responsibleName) || users is null || users.Count == 0)
        {
            return null;
        }

        var target = responsibleName.Trim().ToLowerInvariant();
        var exact = users
            .Where(u =>
                (u.DisplayName ?? string.Empty).Trim().ToLowerInvariant() == target ||
                ((u.Email ?? string.Empty).Split('@')[0].Trim().ToLowerInvariant() == target && !string.IsNullOrWhiteSpace(u.Email)))
            .ToList();

        if (exact.Count == 1)
        {
            return exact[0].Id;
        }

        var firstMatches = users
            .Where(u =>
            {
                var first = (u.DisplayName ?? string.Empty).Trim().ToLowerInvariant().Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault();
                return first == target;
            })
            .ToList();

        return firstMatches.Count == 1 ? firstMatches[0].Id : null;
    }

    public sealed record DraftItemCandidate(
        string Id,
        string Title,
        string TopicId,
        string TopicTitle,
        string TopicType,
        string Status,
        string? DueDate,
        int Priority,
        string? ResponsibleId,
        string? SourceActionItemId);

    public static List<DraftItemCandidate> FlattenDraftItems(DocketMinutesDetailDto? minutesDetail)
    {
        if (minutesDetail is null)
        {
            return [];
        }

        var result = new List<DraftItemCandidate>();
        foreach (var topic in minutesDetail.Topics)
        {
            foreach (var item in topic.ActionItems)
            {
                if (item.Status is "Open" or "Deferred")
                {
                    result.Add(new DraftItemCandidate(
                        item.Id,
                        item.Title,
                        topic.Id,
                        topic.Title,
                        topic.Type,
                        item.Status,
                        item.DueDate,
                        item.Priority,
                        item.ResponsibleId,
                        item.SourceActionItemId));
                }
            }
        }
        return result;
    }

    public static DraftItemCandidate? FindDraftItemMatch(
        string title,
        IReadOnlyList<DraftItemCandidate> draftItems)
    {
        if (draftItems.Count == 0 || string.IsNullOrWhiteSpace(title))
        {
            return null;
        }

        var itemWords = ExtractKeywords(title);
        if (itemWords.Count == 0)
        {
            return null;
        }

        DraftItemCandidate? best = null;
        var bestOverlap = 0;

        foreach (var candidate in draftItems)
        {
            var candWords = ExtractKeywords(candidate.Title);
            var overlap = itemWords.Count(w => candWords.Contains(w));
            if (overlap >= 2 && overlap > bestOverlap)
            {
                bestOverlap = overlap;
                best = candidate;
            }
        }

        return best;
    }

    public static List<ReviewItemDto> BuildReviewItems(
        ExtractionResult extraction,
        IReadOnlyList<DocketUserDto>? users = null,
        DocketMinutesDetailDto? draftMinutes = null)
    {
        var userList = users ?? [];
        var draftItems = FlattenDraftItems(draftMinutes);
        var reviewItems = new List<ReviewItemDto>();

        foreach (var topic in extraction.Topics)
        {
            foreach (var raw in topic.ActionItems)
            {
                var ownerType = string.IsNullOrWhiteSpace(raw.OwnerType) ? "role_or_unknown" : raw.OwnerType;
                var suggestedUserId = MatchUserSuggestion(raw.ResponsibleName, ownerType, userList);
                var matched = FindDraftItemMatch(raw.Title, draftItems);

                reviewItems.Add(new ReviewItemDto
                {
                    Id = Guid.NewGuid().ToString(),
                    Accepted = true,
                    TopicTitle = topic.Title,
                    TopicType = topic.Type,
                    Title = raw.Title,
                    ResponsibleName = raw.ResponsibleName,
                    OwnerType = ownerType,
                    ResponsibleId = suggestedUserId,
                    DueDate = raw.DueDate,
                    DueDateNote = raw.DueDateNote,
                    Priority = raw.Priority is >= 1 and <= 5 ? raw.Priority : 3,
                    AbsentHint = raw.AbsentHint,
                    EvidenceQuote = raw.EvidenceQuote,
                    MatchAction = matched is not null ? "update_existing" : "create_new",
                    MatchedActionItemId = matched?.Id,
                    MatchedActionItemTitle = matched?.Title,
                    SourceActionItemId = null,
                });
            }
        }

        return reviewItems;
    }
}
