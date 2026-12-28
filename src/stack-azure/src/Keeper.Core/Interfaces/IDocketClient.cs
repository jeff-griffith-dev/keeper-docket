using Keeper.Core.Models;

namespace Keeper.Core.Interfaces;

/// <summary>
/// Public Docket REST API client contract (ADR-002).
/// </summary>
public interface IDocketClient
{
    Task<List<DocketUserDto>> ListUsersAsync(
        string? email = null,
        string? q = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketUserDto> GetUserAsync(
        string userId,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<List<DocketOpenItemDto>> GetOpenItemsAsync(
        string userId,
        string? seriesId = null,
        string? project = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<List<DocketSeriesDto>> ListSeriesAsync(
        string? status = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<List<DocketMinutesSummaryDto>> ListMinutesForSeriesAsync(
        string seriesId,
        string? status = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketMinutesDetailDto> GetMinutesAsync(
        string minutesId,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketMinutesDetailDto?> GetDraftMinutesAsync(
        string seriesId,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketMinutesDetailDto> CreateMinutesAsync(
        string seriesId,
        string scheduledFor,
        string? globalNote = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketTopicDto> CreateTopicAsync(
        string minutesId,
        string title,
        string topicType = "Adhoc",
        string? responsibleId = null,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketActionItemDto> GetActionItemAsync(
        string actionItemId,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<List<DocketHistoryNodeDto>> GetActionItemHistoryAsync(
        string actionItemId,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketActionItemDto> CreateActionItemAsync(
        string topicId,
        CreateActionItemRequest request,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketActionItemDto> UpdateActionItemAsync(
        string actionItemId,
        UpdateActionItemRequest request,
        string? actingUserId = null,
        CancellationToken ct = default);

    Task<DocketNoteDto> AppendNoteAsync(
        string actionItemId,
        string text,
        string? actingUserId = null,
        CancellationToken ct = default);
}
