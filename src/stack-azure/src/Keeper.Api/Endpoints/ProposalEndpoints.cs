using System.Text.Json;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Serialization;
using Keeper.Core.Services;

namespace Keeper.Api.Endpoints;

public static class ProposalEndpoints
{
    public sealed class CreateProposalRequest
    {
        public string? Transcript { get; set; }
        public string? SourceChannel { get; set; }
        public string? SeriesId { get; set; }
        public string? MeetingDate { get; set; }
        public string? ChannelRef { get; set; }
    }

    public static void MapProposalEndpoints(this WebApplication app)
    {
        app.MapGet("/proposals", async (string? status, IStagingStore store, CancellationToken ct) =>
        {
            var items = await store.ListProposalsAsync(status, ct);
            return Results.Ok(items);
        });

        app.MapPost("/proposals", async (
            CreateProposalRequest? body,
            TranscriptStagingService stagingService,
            CancellationToken ct) =>
        {
            var transcript = (body?.Transcript ?? string.Empty).Trim();
            if (string.IsNullOrEmpty(transcript))
            {
                return Results.Json(
                    new { title = "ARGUMENT_MISSING", detail = "transcript is required" },
                    statusCode: StatusCodes.Status400BadRequest);
            }

            try
            {
                var proposal = await stagingService.StageTranscriptAsync(
                    transcript: transcript,
                    sourceChannel: string.IsNullOrWhiteSpace(body?.SourceChannel) ? "web" : body!.SourceChannel!.Trim(),
                    seriesId: body?.SeriesId,
                    meetingDate: body?.MeetingDate,
                    channelRef: body?.ChannelRef,
                    ct: ct);
                return Results.Json(proposal, KeeperJson.Default, statusCode: StatusCodes.Status201Created);
            }
            catch (Exception ex)
            {
                return Results.Json(
                    new { title = "EXTRACTION_FAILED", detail = ex.Message },
                    statusCode: StatusCodes.Status422UnprocessableEntity);
            }
        });

        app.MapGet("/proposals/{proposalId}", async (string proposalId, IStagingStore store, CancellationToken ct) =>
        {
            var proposal = await store.GetProposalAsync(proposalId, ct);
            if (proposal is null)
            {
                return Results.Json(
                    new { title = "NOT_FOUND", detail = $"Proposal {proposalId} not found" },
                    statusCode: StatusCodes.Status404NotFound);
            }
            return Results.Json(proposal, KeeperJson.Default);
        });

        app.MapPatch("/proposals/{proposalId}", async (
            string proposalId,
            HttpRequest request,
            IStagingStore store,
            IDocketClient docketClient,
            CancellationToken ct) =>
        {
            var current = await store.GetProposalAsync(proposalId, ct);
            if (current is null)
            {
                return Results.Json(
                    new { title = "NOT_FOUND", detail = $"Proposal {proposalId} not found" },
                    statusCode: StatusCodes.Status404NotFound);
            }

            JsonDocument? doc = null;
            try
            {
                doc = await JsonDocument.ParseAsync(request.Body, cancellationToken: ct);
            }
            catch
            {
                // Empty or invalid body treated as empty object
            }

            using (doc)
            {
                var root = doc?.RootElement;
                JsonElement seriesProp = default;
                var setSeries = root.HasValue && root.Value.ValueKind == JsonValueKind.Object && root.Value.TryGetProperty("seriesId", out seriesProp);
                string? seriesVal = setSeries && seriesProp.ValueKind == JsonValueKind.String ? seriesProp.GetString() : null;

                JsonElement dateProp = default;
                var setDate = root.HasValue && root.Value.ValueKind == JsonValueKind.Object && root.Value.TryGetProperty("meetingDate", out dateProp);
                string? dateVal = setDate && dateProp.ValueKind == JsonValueKind.String ? dateProp.GetString() : null;

                ProposalReviewDto? review = null;
                if (root.HasValue && root.Value.ValueKind == JsonValueKind.Object &&
                    root.Value.TryGetProperty("review", out var reviewProp) &&
                    reviewProp.ValueKind == JsonValueKind.Object)
                {
                    review = reviewProp.Deserialize<ProposalReviewDto>(KeeperJson.Default);
                }

                var newSeries = setSeries ? seriesVal : current.SeriesId;
                if (setSeries && !string.IsNullOrWhiteSpace(newSeries) && review is null)
                {
                    try
                    {
                        var users = await docketClient.ListUsersAsync(ct: ct);
                        var draftMinutes = await docketClient.GetDraftMinutesAsync(newSeries, ct: ct);
                        var reviewItems = ReconcileService.BuildReviewItems(current.Extraction, users, draftMinutes);
                        review = new ProposalReviewDto { Items = reviewItems };
                    }
                    catch
                    {
                        review = current.Review;
                    }
                }

                try
                {
                    var updated = await store.UpdateProposalAsync(
                        proposalId,
                        seriesId: seriesVal,
                        setSeriesId: setSeries,
                        meetingDate: dateVal,
                        setMeetingDate: setDate,
                        review: review,
                        ct: ct);
                    return Results.Json(updated, KeeperJson.Default);
                }
                catch (InvalidOperationException ex)
                {
                    return Results.Json(
                        new { title = "INVALID_STATE", detail = ex.Message },
                        statusCode: StatusCodes.Status409Conflict);
                }
            }
        });

        app.MapPost("/proposals/{proposalId}/commit", async (
            string proposalId,
            HttpRequest request,
            IStagingStore store,
            CommitService commitService,
            CancellationToken ct) =>
        {
            var proposal = await store.GetProposalAsync(proposalId, ct);
            if (proposal is null)
            {
                return Results.Json(
                    new { title = "NOT_FOUND", detail = $"Proposal {proposalId} not found" },
                    statusCode: StatusCodes.Status404NotFound);
            }

            var actingUserId = request.Headers["X-Dev-User-Id"].FirstOrDefault();

            string minutesId;
            CommitResultDto result;
            try
            {
                (minutesId, result) = await commitService.CommitProposalAsync(proposal, actingUserId, ct);
            }
            catch (ArgumentException ex)
            {
                return Results.Json(
                    new { title = "COMMIT_VALIDATION_FAILED", detail = ex.Message },
                    statusCode: StatusCodes.Status422UnprocessableEntity);
            }
            catch (Exception ex)
            {
                return Results.Json(
                    new { title = "COMMIT_FAILED", detail = ex.Message },
                    statusCode: StatusCodes.Status502BadGateway);
            }

            if (result.Errors.Count > 0)
            {
                // Leave pending_review so reviewer can inspect and retry cleanly.
                return Results.Json(
                    new { proposal, result },
                    KeeperJson.Default,
                    statusCode: StatusCodes.Status207MultiStatus);
            }

            var updated = await store.MarkCommittedAsync(proposalId, minutesId, result, ct);
            return Results.Json(new { proposal = updated, result }, KeeperJson.Default);
        });

        app.MapPost("/proposals/{proposalId}/discard", async (
            string proposalId,
            IStagingStore store,
            CancellationToken ct) =>
        {
            try
            {
                var updated = await store.DiscardProposalAsync(proposalId, ct);
                if (updated is null)
                {
                    return Results.Json(
                        new { title = "NOT_FOUND", detail = $"Proposal {proposalId} not found" },
                        statusCode: StatusCodes.Status404NotFound);
                }
                return Results.Json(updated, KeeperJson.Default);
            }
            catch (InvalidOperationException ex)
            {
                return Results.Json(
                    new { title = "INVALID_STATE", detail = ex.Message },
                    statusCode: StatusCodes.Status409Conflict);
            }
        });
    }
}
