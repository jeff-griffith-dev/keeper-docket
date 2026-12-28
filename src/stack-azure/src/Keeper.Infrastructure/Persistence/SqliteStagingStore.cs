using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Serialization;
using Microsoft.EntityFrameworkCore;

namespace Keeper.Infrastructure.Persistence;

/// <summary>
/// Persistent EF Core SQLite store for Keeper staging proposals (ADR-008)
/// and personal "What's New" state (INT-002). Keeps Docket's schema untouched (ADR-002).
/// </summary>
public sealed partial class SqliteStagingStore(IDbContextFactory<KeeperDbContext> dbFactory) : IStagingStore
{
    [GeneratedRegex(@"^\d{4}-\d{2}-\d{2}$")]
    private static partial Regex IsoDateRegex();

    private static string NowIso() => DateTimeOffset.UtcNow.ToString("O");

    private static string ValidateDateString(string value)
    {
        var cleaned = (value ?? string.Empty).Trim();
        if (!IsoDateRegex().IsMatch(cleaned) ||
            !DateOnly.TryParseExact(cleaned, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out _))
        {
            throw new ArgumentException($"Invalid date '{value}'. Expected YYYY-MM-DD.");
        }
        return cleaned;
    }

    private static ProposalDto ToDto(ProposalEntity e) => new()
    {
        Id = e.Id,
        Status = e.Status,
        SourceChannel = e.SourceChannel,
        ChannelRef = e.ChannelRef,
        SeriesId = e.SeriesId,
        MeetingDate = e.MeetingDate,
        RawTranscript = e.RawTranscript,
        Extraction = JsonSerializer.Deserialize<ExtractionResult>(e.ExtractionJson, KeeperJson.Default) ?? new(),
        Review = JsonSerializer.Deserialize<ProposalReviewDto>(e.ReviewJson, KeeperJson.Default) ?? new(),
        CommittedMinutesId = e.CommittedMinutesId,
        CommitResult = string.IsNullOrWhiteSpace(e.CommitResultJson)
            ? null
            : JsonSerializer.Deserialize<CommitResultDto>(e.CommitResultJson, KeeperJson.Default),
        CreatedAt = e.CreatedAt,
        UpdatedAt = e.UpdatedAt,
    };

    private static WatchedItemDto ToDto(WatchedItemEntity e) => new()
    {
        UserId = e.UserId,
        ActionItemId = e.ActionItemId,
        Note = e.Note,
        LastKnownStatus = e.LastKnownStatus,
        SeriesId = e.SeriesId,
        SeriesName = e.SeriesName,
        MinutesId = e.MinutesId,
        TopicTitle = e.TopicTitle,
        CreatedAt = e.CreatedAt,
        UpdatedAt = e.UpdatedAt,
    };

    private static ReminderDto ToDto(ReminderEntity e) => new()
    {
        Id = e.Id,
        UserId = e.UserId,
        ActionItemId = e.ActionItemId,
        RemindOn = e.RemindOn,
        Note = e.Note,
        Status = e.Status,
        CreatedAt = e.CreatedAt,
        UpdatedAt = e.UpdatedAt,
    };

    // ── Proposals (INT-001) ───────────────────────────────────────

    public async Task<ProposalDto> CreateProposalAsync(
        string sourceChannel,
        string rawTranscript,
        ExtractionResult extraction,
        List<ReviewItemDto> reviewItems,
        string? meetingDate = null,
        string? seriesId = null,
        string? channelRef = null,
        CancellationToken ct = default)
    {
        var now = NowIso();
        var entity = new ProposalEntity
        {
            Id = Guid.NewGuid().ToString(),
            Status = "pending_review",
            SourceChannel = sourceChannel,
            ChannelRef = channelRef,
            SeriesId = seriesId,
            MeetingDate = meetingDate ?? extraction.MeetingDate,
            RawTranscript = rawTranscript,
            ExtractionJson = JsonSerializer.Serialize(extraction, KeeperJson.Default),
            ReviewJson = JsonSerializer.Serialize(new ProposalReviewDto { Items = reviewItems }, KeeperJson.Default),
            CreatedAt = now,
            UpdatedAt = now,
        };

        await using var db = await dbFactory.CreateDbContextAsync(ct);
        db.Proposals.Add(entity);
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    public async Task<ProposalDto?> GetProposalAsync(string proposalId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Proposals.AsNoTracking().FirstOrDefaultAsync(x => x.Id == proposalId, ct);
        return entity is null ? null : ToDto(entity);
    }

    public async Task<List<ProposalDto>> ListProposalsAsync(string? status = null, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        IQueryable<ProposalEntity> query = db.Proposals.AsNoTracking();
        if (!string.IsNullOrWhiteSpace(status))
        {
            query = query.Where(x => x.Status == status);
        }

        var rows = await query.OrderByDescending(x => x.CreatedAt).ToListAsync(ct);
        return rows.Select(ToDto).ToList();
    }

    public async Task<ProposalDto?> UpdateProposalAsync(
        string proposalId,
        string? seriesId = null,
        bool setSeriesId = false,
        string? meetingDate = null,
        bool setMeetingDate = false,
        ProposalReviewDto? review = null,
        CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Proposals.FirstOrDefaultAsync(x => x.Id == proposalId, ct);
        if (entity is null)
        {
            return null;
        }
        if (entity.Status != "pending_review")
        {
            throw new InvalidOperationException($"Proposal {proposalId} is '{entity.Status}' and cannot be edited.");
        }

        if (setSeriesId)
        {
            entity.SeriesId = seriesId;
        }
        if (setMeetingDate)
        {
            entity.MeetingDate = meetingDate;
        }
        if (review is not null)
        {
            entity.ReviewJson = JsonSerializer.Serialize(review, KeeperJson.Default);
        }

        entity.UpdatedAt = NowIso();
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    public async Task<ProposalDto?> MarkCommittedAsync(
        string proposalId,
        string minutesId,
        CommitResultDto commitResult,
        CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Proposals.FirstOrDefaultAsync(x => x.Id == proposalId, ct);
        if (entity is null)
        {
            return null;
        }

        entity.Status = "committed";
        entity.CommittedMinutesId = minutesId;
        entity.CommitResultJson = JsonSerializer.Serialize(commitResult, KeeperJson.Default);
        entity.UpdatedAt = NowIso();
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    public async Task<ProposalDto?> DiscardProposalAsync(string proposalId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Proposals.FirstOrDefaultAsync(x => x.Id == proposalId, ct);
        if (entity is null)
        {
            return null;
        }
        if (entity.Status != "pending_review")
        {
            throw new InvalidOperationException($"Proposal {proposalId} is '{entity.Status}' and cannot be discarded.");
        }

        entity.Status = "discarded";
        entity.UpdatedAt = NowIso();
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    // ── Briefing Watermark (INT-002) ──────────────────────────────

    public async Task<string?> GetLastCheckedAtAsync(string userId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.UserBriefingStates.AsNoTracking().FirstOrDefaultAsync(x => x.UserId == userId, ct);
        return entity?.LastCheckedAt;
    }

    public async Task<BriefingAckDto> AckBriefingAsync(string userId, string? at = null, CancellationToken ct = default)
    {
        var ts = string.IsNullOrWhiteSpace(at) ? NowIso() : at.Trim();
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.UserBriefingStates.FirstOrDefaultAsync(x => x.UserId == userId, ct);
        if (entity is null)
        {
            entity = new UserBriefingStateEntity
            {
                UserId = userId,
                LastCheckedAt = ts,
                UpdatedAt = ts,
            };
            db.UserBriefingStates.Add(entity);
        }
        else
        {
            entity.LastCheckedAt = ts;
            entity.UpdatedAt = ts;
        }

        await db.SaveChangesAsync(ct);
        return new BriefingAckDto { UserId = userId, LastCheckedAt = ts };
    }

    // ── Watched Follow-Up Items (INT-002) ─────────────────────────

    public async Task<List<WatchedItemDto>> ListWatchesAsync(string userId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var rows = await db.WatchedItems.AsNoTracking()
            .Where(x => x.UserId == userId)
            .OrderByDescending(x => x.CreatedAt)
            .ToListAsync(ct);
        return rows.Select(ToDto).ToList();
    }

    public async Task<WatchedItemDto?> GetWatchAsync(string userId, string actionItemId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.WatchedItems.AsNoTracking()
            .FirstOrDefaultAsync(x => x.UserId == userId && x.ActionItemId == actionItemId, ct);
        return entity is null ? null : ToDto(entity);
    }

    public async Task<WatchedItemDto> AddWatchAsync(
        string userId,
        string actionItemId,
        string? note = null,
        string? lastKnownStatus = null,
        string? seriesId = null,
        string? seriesName = null,
        string? minutesId = null,
        string? topicTitle = null,
        CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(actionItemId))
        {
            throw new ArgumentException("actionItemId is required.");
        }

        var aid = actionItemId.Trim();
        var cleanedNote = string.IsNullOrWhiteSpace(note) ? null : note.Trim();
        var now = NowIso();

        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.WatchedItems
            .FirstOrDefaultAsync(x => x.UserId == userId && x.ActionItemId == aid, ct);

        if (entity is null)
        {
            entity = new WatchedItemEntity
            {
                UserId = userId,
                ActionItemId = aid,
                Note = cleanedNote,
                LastKnownStatus = lastKnownStatus,
                SeriesId = seriesId,
                SeriesName = seriesName,
                MinutesId = minutesId,
                TopicTitle = topicTitle,
                CreatedAt = now,
                UpdatedAt = now,
            };
            db.WatchedItems.Add(entity);
        }
        else
        {
            if (cleanedNote is not null) entity.Note = cleanedNote;
            if (lastKnownStatus is not null) entity.LastKnownStatus = lastKnownStatus;
            if (seriesId is not null) entity.SeriesId = seriesId;
            if (seriesName is not null) entity.SeriesName = seriesName;
            if (minutesId is not null) entity.MinutesId = minutesId;
            if (topicTitle is not null) entity.TopicTitle = topicTitle;
            entity.UpdatedAt = now;
        }

        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    public async Task<bool> RemoveWatchAsync(string userId, string actionItemId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.WatchedItems
            .FirstOrDefaultAsync(x => x.UserId == userId && x.ActionItemId == actionItemId, ct);
        if (entity is null)
        {
            return false;
        }

        db.WatchedItems.Remove(entity);
        await db.SaveChangesAsync(ct);
        return true;
    }

    // ── Personal Self-Reminders (INT-002) ─────────────────────────

    public async Task<List<ReminderDto>> ListRemindersAsync(
        string userId,
        bool includeDismissed = false,
        CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        IQueryable<ReminderEntity> query = db.Reminders.AsNoTracking().Where(x => x.UserId == userId);
        if (!includeDismissed)
        {
            query = query.Where(x => x.Status == "active");
        }

        var rows = await query
            .OrderBy(x => x.RemindOn)
            .ThenBy(x => x.CreatedAt)
            .ToListAsync(ct);
        return rows.Select(ToDto).ToList();
    }

    public async Task<ReminderDto?> GetReminderAsync(string reminderId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Reminders.AsNoTracking().FirstOrDefaultAsync(x => x.Id == reminderId, ct);
        return entity is null ? null : ToDto(entity);
    }

    public async Task<ReminderDto> UpsertReminderAsync(
        string userId,
        string actionItemId,
        string remindOn,
        string? note = null,
        CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(actionItemId))
        {
            throw new ArgumentException("actionItemId is required.");
        }

        var aid = actionItemId.Trim();
        var validDate = ValidateDateString(remindOn);
        var cleanedNote = string.IsNullOrWhiteSpace(note) ? null : note.Trim();
        var now = NowIso();

        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var existing = await db.Reminders
            .Where(x => x.UserId == userId && x.ActionItemId == aid && x.Status == "active")
            .OrderByDescending(x => x.CreatedAt)
            .FirstOrDefaultAsync(ct);

        if (existing is not null)
        {
            existing.RemindOn = validDate;
            existing.Note = cleanedNote;
            existing.UpdatedAt = now;
            await db.SaveChangesAsync(ct);
            return ToDto(existing);
        }

        var entity = new ReminderEntity
        {
            Id = Guid.NewGuid().ToString(),
            UserId = userId,
            ActionItemId = aid,
            RemindOn = validDate,
            Note = cleanedNote,
            Status = "active",
            CreatedAt = now,
            UpdatedAt = now,
        };
        db.Reminders.Add(entity);
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }

    public async Task<ReminderDto?> DismissReminderAsync(string userId, string reminderId, CancellationToken ct = default)
    {
        await using var db = await dbFactory.CreateDbContextAsync(ct);
        var entity = await db.Reminders.FirstOrDefaultAsync(x => x.Id == reminderId && x.UserId == userId, ct);
        if (entity is null)
        {
            return null;
        }

        entity.Status = "dismissed";
        entity.UpdatedAt = NowIso();
        await db.SaveChangesAsync(ct);
        return ToDto(entity);
    }
}
