using System.Globalization;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;

namespace Keeper.Core.Services;

/// <summary>
/// Confirmation-triggered writer from a reviewed Keeper proposal to Docket.
/// Uses Docket's public REST API only (ADR-002, ADR-008).
/// </summary>
public sealed class CommitService(IDocketClient docketClient)
{
    private static string MeetingDateToNoonUtcIso(string meetingDate)
    {
        var parsed = DateOnly.ParseExact(meetingDate, "yyyy-MM-dd", CultureInfo.InvariantCulture);
        var dto = new DateTimeOffset(parsed.Year, parsed.Month, parsed.Day, 12, 0, 0, TimeSpan.Zero);
        return dto.ToString("yyyy-MM-ddTHH:mm:ss+00:00", CultureInfo.InvariantCulture);
    }

    private static (string SeriesId, string MeetingDate, List<ReviewItemDto> Accepted) ValidateReadyToCommit(ProposalDto proposal)
    {
        if (proposal.Status != "pending_review")
        {
            throw new ArgumentException($"Proposal is '{proposal.Status}', not 'pending_review'.");
        }

        if (string.IsNullOrWhiteSpace(proposal.SeriesId))
        {
            throw new ArgumentException("A target MeetingSeries must be selected before committing.");
        }

        if (string.IsNullOrWhiteSpace(proposal.MeetingDate) || !ExtractionValidator.IsIsoDate(proposal.MeetingDate))
        {
            throw new ArgumentException("A meeting date (YYYY-MM-DD) must be set before committing.");
        }

        var accepted = proposal.Review.Items.Where(i => i.Accepted).ToList();
        if (accepted.Count == 0)
        {
            throw new ArgumentException("At least one item must be accepted before committing.");
        }

        foreach (var item in accepted)
        {
            if (item.MatchAction == "update_existing")
            {
                if (string.IsNullOrWhiteSpace(item.MatchedActionItemId))
                {
                    throw new ArgumentException(
                        $"Item '{item.Title}' is set to update an existing item but has no matchedActionItemId.");
                }
            }
            else
            {
                if (string.IsNullOrWhiteSpace(item.ResponsibleId))
                {
                    throw new ArgumentException(
                        $"Item '{item.Title}' has no resolved responsibleId. Assign a real Docket user or reject the item before committing.");
                }
                if (item.TopicType is not ("Adhoc" or "Recurring"))
                {
                    throw new ArgumentException($"Item '{item.Title}' has invalid topicType '{item.TopicType}'.");
                }
                if (item.Priority is < 1 or > 5)
                {
                    throw new ArgumentException($"Item '{item.Title}' has invalid priority '{item.Priority}' (must be 1..5).");
                }
            }
        }

        return (proposal.SeriesId, proposal.MeetingDate, accepted);
    }

    public async Task<(string MinutesId, CommitResultDto Result)> CommitProposalAsync(
        ProposalDto proposal,
        string? actingUserId = null,
        CancellationToken ct = default)
    {
        var (seriesId, meetingDate, accepted) = ValidateReadyToCommit(proposal);

        // Reuse existing Draft Minutes (pre-creation gate) or create one
        var draft = await docketClient.GetDraftMinutesAsync(seriesId, actingUserId, ct);
        DocketMinutesDetailDto minutes;
        bool createdMinutes;

        if (draft is not null)
        {
            minutes = draft;
            createdMinutes = false;
        }
        else
        {
            minutes = await docketClient.CreateMinutesAsync(
                seriesId: seriesId,
                scheduledFor: MeetingDateToNoonUtcIso(meetingDate),
                actingUserId: actingUserId,
                ct: ct);
            createdMinutes = true;
        }

        var minutesId = minutes.Id;

        var existingTopics = new Dictionary<string, DocketTopicDto>(StringComparer.OrdinalIgnoreCase);
        foreach (var topic in minutes.Topics)
        {
            existingTopics[topic.Title.Trim()] = topic;
        }

        var createdItems = new List<string>();
        var updatedItems = new List<string>();
        var errors = new List<CommitItemErrorDto>();

        foreach (var item in accepted)
        {
            var quote = (item.EvidenceQuote ?? string.Empty).Trim();
            var provenanceNote = !string.IsNullOrEmpty(quote)
                ? $"Extracted from transcript ({meetingDate}): \"{quote}\""
                : $"Confirmed from transcript ({meetingDate}) via Keeper.";

            try
            {
                if (item.MatchAction == "update_existing")
                {
                    var targetId = item.MatchedActionItemId!;
                    var patch = new UpdateActionItemRequest
                    {
                        Title = string.IsNullOrWhiteSpace(item.Title) ? null : item.Title,
                        DueDate = string.IsNullOrWhiteSpace(item.DueDate) ? null : item.DueDate,
                        Priority = item.Priority,
                    };
                    await docketClient.UpdateActionItemAsync(targetId, patch, actingUserId, ct);
                    await docketClient.AppendNoteAsync(targetId, provenanceNote, actingUserId, ct);
                    updatedItems.Add(targetId);
                }
                else
                {
                    var topicTitle = item.TopicTitle.Trim();
                    if (!existingTopics.TryGetValue(topicTitle, out var topic))
                    {
                        topic = await docketClient.CreateTopicAsync(
                            minutesId: minutesId,
                            title: topicTitle,
                            topicType: item.TopicType,
                            actingUserId: actingUserId,
                            ct: ct);
                        existingTopics[topicTitle] = topic;
                    }

                    var created = await docketClient.CreateActionItemAsync(
                        topicId: topic.Id,
                        request: new CreateActionItemRequest
                        {
                            Title = item.Title,
                            ResponsibleId = item.ResponsibleId!,
                            DueDate = string.IsNullOrWhiteSpace(item.DueDate) ? null : item.DueDate,
                            Priority = item.Priority,
                            IsRecurring = false,
                            AssignedInAbsentia = item.AbsentHint ? true : null,
                            SourceActionItemId = string.IsNullOrWhiteSpace(item.SourceActionItemId) ? null : item.SourceActionItemId,
                        },
                        actingUserId: actingUserId,
                        ct: ct);

                    await docketClient.AppendNoteAsync(created.Id, provenanceNote, actingUserId, ct);
                    createdItems.Add(created.Id);
                }
            }
            catch (Exception ex)
            {
                errors.Add(new CommitItemErrorDto { Title = item.Title, Error = ex.Message });
            }
        }

        var result = new CommitResultDto
        {
            MinutesId = minutesId,
            CreatedMinutes = createdMinutes,
            CreatedItemIds = createdItems,
            UpdatedItemIds = updatedItems,
            Errors = errors,
        };

        return (minutesId, result);
    }
}
