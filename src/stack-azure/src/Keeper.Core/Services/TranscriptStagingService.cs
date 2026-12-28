using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Microsoft.Extensions.Logging;

namespace Keeper.Core.Services;

/// <summary>
/// Stages a transcript into a persistent pending_review proposal (ADR-008).
/// Never mutates Docket; fetches users & Draft Minutes purely for non-binding suggestions.
/// </summary>
public sealed class TranscriptStagingService(
    ICommitmentExtractor extractor,
    IStagingStore store,
    IDocketClient docketClient,
    ILogger<TranscriptStagingService> logger)
{
    public async Task<ProposalDto> StageTranscriptAsync(
        string transcript,
        string sourceChannel = "web",
        string? seriesId = null,
        string? meetingDate = null,
        string? channelRef = null,
        CancellationToken ct = default)
    {
        var effectiveDate = !string.IsNullOrWhiteSpace(meetingDate)
            ? meetingDate.Trim()
            : ExtractionValidator.ParseMeetingDateFromTranscript(transcript);

        var extraction = await extractor.ExtractCommitmentsAsync(transcript, effectiveDate, ct);
        if (!string.IsNullOrWhiteSpace(effectiveDate) && string.IsNullOrWhiteSpace(extraction.MeetingDate))
        {
            extraction.MeetingDate = effectiveDate;
        }

        List<DocketUserDto> users = [];
        DocketMinutesDetailDto? draftMinutes = null;
        var resolvedSeriesId = string.IsNullOrWhiteSpace(seriesId) ? null : seriesId.Trim();

        try
        {
            users = await docketClient.ListUsersAsync(ct: ct);
            if (!string.IsNullOrWhiteSpace(resolvedSeriesId))
            {
                draftMinutes = await docketClient.GetDraftMinutesAsync(resolvedSeriesId, ct: ct);
            }
            else
            {
                var allSeries = await docketClient.ListSeriesAsync(ct: ct);
                var activeSeries = allSeries.Where(s => string.Equals(s.Status, "Active", StringComparison.OrdinalIgnoreCase)).ToList();
                if (activeSeries.Count == 1)
                {
                    resolvedSeriesId = activeSeries[0].Id;
                    draftMinutes = await docketClient.GetDraftMinutesAsync(resolvedSeriesId, ct: ct);
                }
            }
        }
        catch (Exception ex)
        {
            // Staging must still succeed even if Docket is momentarily unreachable.
            logger.LogWarning(ex, "Could not fetch Docket context for review suggestions.");
        }

        var reviewItems = ReconcileService.BuildReviewItems(extraction, users, draftMinutes);

        return await store.CreateProposalAsync(
            sourceChannel: sourceChannel,
            rawTranscript: transcript,
            extraction: extraction,
            reviewItems: reviewItems,
            meetingDate: extraction.MeetingDate ?? effectiveDate,
            seriesId: resolvedSeriesId,
            channelRef: channelRef,
            ct: ct);
    }
}
