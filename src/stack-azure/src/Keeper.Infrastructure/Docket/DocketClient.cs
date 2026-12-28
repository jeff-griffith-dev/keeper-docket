using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Serialization;

namespace Keeper.Infrastructure.Docket;

/// <summary>
/// Typed HTTP client for Docket's public REST API (ADR-002).
/// Forwards X-Dev-User-Id when actingUserId is supplied.
/// </summary>
public sealed class DocketClient(HttpClient http) : IDocketClient
{
    private static readonly JsonSerializerOptions OmitNullOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        PropertyNameCaseInsensitive = true,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    };

    private static string BuildQuery(string path, params (string Key, string? Value)[] parameters)
    {
        var pairs = parameters
            .Where(p => !string.IsNullOrWhiteSpace(p.Value))
            .Select(p => $"{Uri.EscapeDataString(p.Key)}={Uri.EscapeDataString(p.Value!)}")
            .ToList();
        return pairs.Count == 0 ? path : $"{path}?{string.Join("&", pairs)}";
    }

    private async Task<T> SendJsonAsync<T>(
        HttpMethod method,
        string relativeUrl,
        object? payload,
        string? actingUserId,
        CancellationToken ct)
    {
        using var req = new HttpRequestMessage(method, relativeUrl);
        req.Headers.Add("Accept", "application/json");
        if (!string.IsNullOrWhiteSpace(actingUserId))
        {
            req.Headers.Add("X-Dev-User-Id", actingUserId);
        }
        if (payload is not null)
        {
            var json = JsonSerializer.Serialize(payload, OmitNullOptions);
            req.Content = new StringContent(json, Encoding.UTF8, "application/json");
        }

        using var resp = await http.SendAsync(req, ct);
        if (!resp.IsSuccessStatusCode)
        {
            var body = await resp.Content.ReadAsStringAsync(ct);
            throw new HttpRequestException(
                $"Docket {method} {relativeUrl} failed ({(int)resp.StatusCode} {resp.ReasonPhrase}): {body}",
                null,
                resp.StatusCode);
        }

        var result = await resp.Content.ReadFromJsonAsync<T>(KeeperJson.Default, ct);
        return result ?? throw new InvalidOperationException($"Empty JSON response from Docket {method} {relativeUrl}.");
    }

    public Task<List<DocketUserDto>> ListUsersAsync(
        string? email = null,
        string? q = null,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<List<DocketUserDto>>(
            HttpMethod.Get,
            BuildQuery("/users", ("email", email), ("q", q)),
            null,
            actingUserId,
            ct);

    public Task<DocketUserDto> GetUserAsync(
        string userId,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketUserDto>(
            HttpMethod.Get,
            $"/users/{Uri.EscapeDataString(userId)}",
            null,
            actingUserId,
            ct);

    public Task<List<DocketOpenItemDto>> GetOpenItemsAsync(
        string userId,
        string? seriesId = null,
        string? project = null,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<List<DocketOpenItemDto>>(
            HttpMethod.Get,
            BuildQuery($"/users/{Uri.EscapeDataString(userId)}/open-items", ("seriesId", seriesId), ("project", project)),
            null,
            actingUserId ?? userId,
            ct);

    public Task<List<DocketSeriesDto>> ListSeriesAsync(
        string? status = null,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<List<DocketSeriesDto>>(
            HttpMethod.Get,
            BuildQuery("/series", ("status", status)),
            null,
            actingUserId,
            ct);

    public Task<List<DocketMinutesSummaryDto>> ListMinutesForSeriesAsync(
        string seriesId,
        string? status = null,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<List<DocketMinutesSummaryDto>>(
            HttpMethod.Get,
            BuildQuery($"/series/{Uri.EscapeDataString(seriesId)}/minutes", ("status", status)),
            null,
            actingUserId,
            ct);

    public Task<DocketMinutesDetailDto> GetMinutesAsync(
        string minutesId,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketMinutesDetailDto>(
            HttpMethod.Get,
            $"/minutes/{Uri.EscapeDataString(minutesId)}",
            null,
            actingUserId,
            ct);

    public async Task<DocketMinutesDetailDto?> GetDraftMinutesAsync(
        string seriesId,
        string? actingUserId = null,
        CancellationToken ct = default)
    {
        var drafts = await ListMinutesForSeriesAsync(seriesId, status: "Draft", actingUserId: actingUserId, ct: ct);
        if (drafts.Count == 0)
        {
            return null;
        }
        return await GetMinutesAsync(drafts[^1].Id, actingUserId: actingUserId, ct: ct);
    }

    public Task<DocketMinutesDetailDto> CreateMinutesAsync(
        string seriesId,
        string scheduledFor,
        string? globalNote = null,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketMinutesDetailDto>(
            HttpMethod.Post,
            "/minutes",
            new { seriesId, scheduledFor, globalNote },
            actingUserId,
            ct);

    public Task<DocketTopicDto> CreateTopicAsync(
        string minutesId,
        string title,
        string topicType = "Adhoc",
        string? responsibleId = null,
        string? actingUserId = null,
        CancellationToken ct = default)
    {
        if (topicType is not ("Adhoc" or "Recurring"))
        {
            throw new ArgumentException($"Invalid topicType '{topicType}'. Must be 'Adhoc' or 'Recurring'.");
        }
        return SendJsonAsync<DocketTopicDto>(
            HttpMethod.Post,
            $"/minutes/{Uri.EscapeDataString(minutesId)}/topics",
            new { title, type = topicType, responsibleId },
            actingUserId,
            ct);
    }

    public Task<DocketActionItemDto> GetActionItemAsync(
        string actionItemId,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketActionItemDto>(
            HttpMethod.Get,
            $"/action-items/{Uri.EscapeDataString(actionItemId)}",
            null,
            actingUserId,
            ct);

    public Task<List<DocketHistoryNodeDto>> GetActionItemHistoryAsync(
        string actionItemId,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<List<DocketHistoryNodeDto>>(
            HttpMethod.Get,
            $"/action-items/{Uri.EscapeDataString(actionItemId)}/history",
            null,
            actingUserId,
            ct);

    public Task<DocketActionItemDto> CreateActionItemAsync(
        string topicId,
        CreateActionItemRequest request,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketActionItemDto>(
            HttpMethod.Post,
            $"/topics/{Uri.EscapeDataString(topicId)}/action-items",
            request,
            actingUserId,
            ct);

    public Task<DocketActionItemDto> UpdateActionItemAsync(
        string actionItemId,
        UpdateActionItemRequest request,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketActionItemDto>(
            HttpMethod.Patch,
            $"/action-items/{Uri.EscapeDataString(actionItemId)}",
            request,
            actingUserId,
            ct);

    public Task<DocketNoteDto> AppendNoteAsync(
        string actionItemId,
        string text,
        string? actingUserId = null,
        CancellationToken ct = default)
        => SendJsonAsync<DocketNoteDto>(
            HttpMethod.Post,
            $"/action-items/{Uri.EscapeDataString(actionItemId)}/notes",
            new { text },
            actingUserId,
            ct);
}
