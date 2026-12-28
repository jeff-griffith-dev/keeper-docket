using Keeper.Core.Models;

namespace Keeper.Core.Interfaces;

public interface IStagingStore
{
    Task<ProposalDto> CreateProposalAsync(
        string sourceChannel,
        string rawTranscript,
        ExtractionResult extraction,
        List<ReviewItemDto> reviewItems,
        string? meetingDate = null,
        string? seriesId = null,
        string? channelRef = null,
        CancellationToken ct = default);

    Task<ProposalDto?> GetProposalAsync(string proposalId, CancellationToken ct = default);

    Task<List<ProposalDto>> ListProposalsAsync(string? status = null, CancellationToken ct = default);

    Task<ProposalDto?> UpdateProposalAsync(
        string proposalId,
        string? seriesId = null,
        bool setSeriesId = false,
        string? meetingDate = null,
        bool setMeetingDate = false,
        ProposalReviewDto? review = null,
        CancellationToken ct = default);

    Task<ProposalDto?> MarkCommittedAsync(
        string proposalId,
        string minutesId,
        CommitResultDto commitResult,
        CancellationToken ct = default);

    Task<ProposalDto?> DiscardProposalAsync(string proposalId, CancellationToken ct = default);

    Task<string?> GetLastCheckedAtAsync(string userId, CancellationToken ct = default);

    Task<BriefingAckDto> AckBriefingAsync(string userId, string? at = null, CancellationToken ct = default);

    Task<List<WatchedItemDto>> ListWatchesAsync(string userId, CancellationToken ct = default);

    Task<WatchedItemDto?> GetWatchAsync(string userId, string actionItemId, CancellationToken ct = default);

    Task<WatchedItemDto> AddWatchAsync(
        string userId,
        string actionItemId,
        string? note = null,
        string? lastKnownStatus = null,
        string? seriesId = null,
        string? seriesName = null,
        string? minutesId = null,
        string? topicTitle = null,
        CancellationToken ct = default);

    Task<bool> RemoveWatchAsync(string userId, string actionItemId, CancellationToken ct = default);

    Task<List<ReminderDto>> ListRemindersAsync(
        string userId,
        bool includeDismissed = false,
        CancellationToken ct = default);

    Task<ReminderDto?> GetReminderAsync(string reminderId, CancellationToken ct = default);

    Task<ReminderDto> UpsertReminderAsync(
        string userId,
        string actionItemId,
        string remindOn,
        string? note = null,
        CancellationToken ct = default);

    Task<ReminderDto?> DismissReminderAsync(string userId, string reminderId, CancellationToken ct = default);
}
