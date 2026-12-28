using System.Text.Json;
using Keeper.Core.Interfaces;
using Keeper.Core.Serialization;
using Keeper.Core.Services;
using Keeper.Infrastructure.Docket;
using Microsoft.Extensions.Options;

namespace Keeper.Api.Endpoints;

public static class BriefingEndpoints
{
    public sealed class AckRequest
    {
        public string? At { get; set; }
    }

    public sealed class CreateWatchRequest
    {
        public string? ActionItemId { get; set; }
        public string? Note { get; set; }
        public string? LastKnownStatus { get; set; }
        public string? SeriesId { get; set; }
        public string? SeriesName { get; set; }
        public string? MinutesId { get; set; }
        public string? TopicTitle { get; set; }
    }

    public sealed class CreateReminderRequest
    {
        public string? ActionItemId { get; set; }
        public string? RemindOn { get; set; }
        public string? Note { get; set; }
    }

    private static string ResolveActingUserId(HttpRequest request, IOptions<DocketOptions> docketOptions)
    {
        var hdr = request.Headers["X-Dev-User-Id"].FirstOrDefault()?.Trim();
        if (!string.IsNullOrEmpty(hdr))
        {
            return hdr;
        }
        var qp = request.Query["userId"].FirstOrDefault()?.Trim();
        if (!string.IsNullOrEmpty(qp))
        {
            return qp;
        }
        return string.IsNullOrWhiteSpace(docketOptions.Value.StubUserId)
            ? DocketOptions.DefaultStubUserId
            : docketOptions.Value.StubUserId.Trim();
    }

    public static void MapBriefingEndpoints(this WebApplication app)
    {
        app.MapGet("/whats-new", async (
            HttpRequest request,
            string? today,
            BriefingService briefingService,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            try
            {
                var payload = await briefingService.BuildBriefingAsync(userId, todayParam: today, ct: ct);
                return Results.Json(payload, KeeperJson.Default);
            }
            catch (Exception ex)
            {
                return Results.Json(
                    new { title = "BRIEFING_FAILED", detail = ex.Message },
                    statusCode: StatusCodes.Status502BadGateway);
            }
        });

        app.MapPost("/whats-new/ack", async (
            HttpRequest request,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            AckRequest? body = null;
            try
            {
                if (request.ContentLength is null or > 0)
                {
                    body = await JsonSerializer.DeserializeAsync<AckRequest>(request.Body, KeeperJson.Default, ct);
                }
            }
            catch
            {
                // Empty body is valid
            }

            var res = await store.AckBriefingAsync(userId, body?.At, ct);
            return Results.Json(res, KeeperJson.Default);
        });

        app.MapGet("/watches", async (
            HttpRequest request,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var watches = await store.ListWatchesAsync(userId, ct);
            return Results.Json(watches, KeeperJson.Default);
        });

        app.MapPost("/watches", async (
            HttpRequest request,
            CreateWatchRequest? body,
            IStagingStore store,
            IDocketClient docketClient,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var actionItemId = (body?.ActionItemId ?? string.Empty).Trim();
            if (string.IsNullOrEmpty(actionItemId))
            {
                return Results.Json(
                    new { title = "ARGUMENT_MISSING", detail = "actionItemId is required" },
                    statusCode: StatusCodes.Status400BadRequest);
            }

            var lastKnownStatus = body?.LastKnownStatus;
            if (string.IsNullOrWhiteSpace(lastKnownStatus))
            {
                try
                {
                    var live = await docketClient.GetActionItemAsync(actionItemId, actingUserId: userId, ct: ct);
                    lastKnownStatus = live.Status;
                }
                catch
                {
                    lastKnownStatus = null;
                }
            }

            try
            {
                var watch = await store.AddWatchAsync(
                    userId,
                    actionItemId,
                    note: body?.Note,
                    lastKnownStatus: lastKnownStatus,
                    seriesId: body?.SeriesId,
                    seriesName: body?.SeriesName,
                    minutesId: body?.MinutesId,
                    topicTitle: body?.TopicTitle,
                    ct: ct);
                return Results.Json(watch, KeeperJson.Default, statusCode: StatusCodes.Status201Created);
            }
            catch (ArgumentException ex)
            {
                return Results.Json(
                    new { title = "INVALID_ARGUMENT", detail = ex.Message },
                    statusCode: StatusCodes.Status400BadRequest);
            }
        });

        app.MapDelete("/watches/{actionItemId}", async (
            string actionItemId,
            HttpRequest request,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var removed = await store.RemoveWatchAsync(userId, actionItemId, ct);
            if (!removed)
            {
                return Results.Json(
                    new { title = "NOT_FOUND", detail = $"Watch for {actionItemId} not found" },
                    statusCode: StatusCodes.Status404NotFound);
            }
            return Results.NoContent();
        });

        app.MapGet("/reminders", async (
            HttpRequest request,
            string? includeDismissed,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var inc = string.Equals(includeDismissed, "true", StringComparison.OrdinalIgnoreCase);
            var reminders = await store.ListRemindersAsync(userId, inc, ct);
            return Results.Json(reminders, KeeperJson.Default);
        });

        app.MapPost("/reminders", async (
            HttpRequest request,
            CreateReminderRequest? body,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var actionItemId = (body?.ActionItemId ?? string.Empty).Trim();
            var remindOn = (body?.RemindOn ?? string.Empty).Trim();
            if (string.IsNullOrEmpty(actionItemId) || string.IsNullOrEmpty(remindOn))
            {
                return Results.Json(
                    new { title = "ARGUMENT_MISSING", detail = "actionItemId and remindOn (YYYY-MM-DD) are required" },
                    statusCode: StatusCodes.Status400BadRequest);
            }

            try
            {
                var rem = await store.UpsertReminderAsync(userId, actionItemId, remindOn, body?.Note, ct);
                return Results.Json(rem, KeeperJson.Default, statusCode: StatusCodes.Status201Created);
            }
            catch (ArgumentException ex)
            {
                return Results.Json(
                    new { title = "INVALID_ARGUMENT", detail = ex.Message },
                    statusCode: StatusCodes.Status400BadRequest);
            }
        });

        app.MapDelete("/reminders/{reminderId}", async (
            string reminderId,
            HttpRequest request,
            IStagingStore store,
            IOptions<DocketOptions> docketOptions,
            CancellationToken ct) =>
        {
            var userId = ResolveActingUserId(request, docketOptions);
            var dismissed = await store.DismissReminderAsync(userId, reminderId, ct);
            if (dismissed is null)
            {
                return Results.Json(
                    new { title = "NOT_FOUND", detail = $"Reminder {reminderId} not found" },
                    statusCode: StatusCodes.Status404NotFound);
            }
            return Results.Json(dismissed, KeeperJson.Default);
        });
    }
}
