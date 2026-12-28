using System.Globalization;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Microsoft.Extensions.Logging;

namespace Keeper.Core.Services;

/// <summary>
/// Deterministic "What's New" personal briefing aggregator (INT-002 / INT-003).
/// Purely deterministic (zero LLM calls) matching src/core/prompts/whats_new.v1.schema.json
/// and src/keeper-portable/src/keeper/briefing.py.
/// </summary>
public sealed class BriefingService(
    IStagingStore store,
    IDocketClient docketClient,
    ILogger<BriefingService> logger)
{
    public const int FirstVisitWindowDays = 7;

    public static DateTimeOffset? ParseIsoUtc(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return null;
        }
        if (DateTimeOffset.TryParse(
                raw.Trim(),
                CultureInfo.InvariantCulture,
                DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal,
                out var dt))
        {
            return dt.ToUniversalTime();
        }
        return null;
    }

    public static DateOnly? ParseLocalDate(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return null;
        }
        var part = raw.Trim().Split('T')[0];
        return DateOnly.TryParseExact(part, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date)
            ? date
            : null;
    }

    public static string ClassifyUrgency(string? dueDateStr, DateOnly today)
    {
        var due = ParseLocalDate(dueDateStr);
        if (due is null)
        {
            return "noDate";
        }
        var diff = due.Value.DayNumber - today.DayNumber;
        if (diff < 0) return "overdue";
        if (diff == 0) return "dueToday";
        if (diff <= 7) return "dueThisWeek";
        return "onTrack";
    }

    private static NotePreviewDto? ToNotePreview(DocketNoteDto? note, Dictionary<string, DocketUserDto> usersMap)
    {
        if (note is null)
        {
            return null;
        }
        var authorId = note.AuthorId ?? note.Author?.Id;
        var authorName = note.Author?.DisplayName
            ?? (authorId is not null && usersMap.TryGetValue(authorId, out var u) ? u.DisplayName : null)
            ?? "Unknown";

        return new NotePreviewDto
        {
            Id = note.Id,
            Text = note.Text ?? string.Empty,
            Phase = note.Phase,
            AuthorId = authorId,
            AuthorName = authorName,
            CreatedAt = note.CreatedAt,
        };
    }

    private static bool IsAfter(string? tsStr, DateTimeOffset? cutoff)
    {
        if (cutoff is null) return false;
        var dt = ParseIsoUtc(tsStr);
        return dt is not null && dt.Value > cutoff.Value;
    }

    private static string ShortId(string id) => id.Length >= 8 ? id[..8] : id;

    private static string? JoinNonEmpty(string? a, string? b)
    {
        var parts = new[] { a, b }.Where(s => !string.IsNullOrWhiteSpace(s)).ToArray();
        return parts.Length == 0 ? null : string.Join(" · ", parts);
    }

    private sealed record ReminderContext(
        string Id,
        string Title,
        string? Status,
        string? DueDate,
        string? SeriesName,
        string? MinutesId,
        string? ResponsibleName);

    public async Task<WhatsNewBriefingDto> BuildBriefingAsync(
        string userId,
        string? todayParam = null,
        DateTimeOffset? now = null,
        CancellationToken ct = default)
    {
        var nowUtc = now?.ToUniversalTime() ?? DateTimeOffset.UtcNow;
        var todayDate = !string.IsNullOrWhiteSpace(todayParam)
            ? (ParseLocalDate(todayParam) ?? DateOnly.FromDateTime(nowUtc.UtcDateTime))
            : DateOnly.FromDateTime(DateTime.Today);

        var lastCheckedStr = await store.GetLastCheckedAtAsync(userId, ct);
        var lastCheckedDt = ParseIsoUtc(lastCheckedStr);
        var firstVisit = lastCheckedDt is null;
        var cutoffDt = lastCheckedDt ?? nowUtc.AddDays(-FirstVisitWindowDays);

        // ── Fetch users map & active user profile ─────────────────
        var usersMap = new Dictionary<string, DocketUserDto>(StringComparer.OrdinalIgnoreCase);
        try
        {
            var users = await docketClient.ListUsersAsync(actingUserId: userId, ct: ct);
            foreach (var u in users)
            {
                usersMap[u.Id] = u;
            }
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "Could not list Docket users for briefing.");
        }

        if (!usersMap.TryGetValue(userId, out var userProfile))
        {
            try
            {
                userProfile = await docketClient.GetUserAsync(userId, actingUserId: userId, ct: ct);
                usersMap[userId] = userProfile;
            }
            catch
            {
                userProfile = new DocketUserDto { Id = userId, DisplayName = ShortId(userId), Email = null };
            }
        }

        // ── Load personal SQLite state ────────────────────────────
        var activeReminders = await store.ListRemindersAsync(userId, includeDismissed: false, ct);
        var remindersByItem = activeReminders
            .GroupBy(r => r.ActionItemId, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase);

        var watches = await store.ListWatchesAsync(userId, ct);
        var pendingProposalsRaw = await store.ListProposalsAsync("pending_review", ct);

        var whatsNew = new List<WhatsNewEventDto>();

        // ── 1. My Open Items ──────────────────────────────────────
        var rawOpenItems = await docketClient.GetOpenItemsAsync(userId, actingUserId: userId, ct: ct);

        var buckets = new BriefingItemBucketsDto();
        var inAbsentiaCount = 0;
        var itemIndex = new Dictionary<string, ReminderContext>(StringComparer.OrdinalIgnoreCase);

        foreach (var raw in rawOpenItems)
        {
            var itemId = raw.Id;
            DocketActionItemDto? detail = null;
            try
            {
                detail = await docketClient.GetActionItemAsync(itemId, actingUserId: userId, ct: ct);
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "Could not fetch detail for open item {ItemId}.", itemId);
            }

            var notes = detail?.Notes ?? [];
            var labels = detail?.Labels ?? [];
            var sourceId = detail?.SourceActionItemId;
            var createdAt = raw.CreatedAt ?? detail?.CreatedAt;
            var updatedAt = detail?.UpdatedAt ?? createdAt;
            var isCarried = !string.IsNullOrWhiteSpace(sourceId);
            var inAbsentia = raw.AssignedInAbsentia;
            if (inAbsentia)
            {
                inAbsentiaCount++;
            }

            var isCreatedNew = IsAfter(createdAt, cutoffDt) || (firstVisit && inAbsentia);

            var newNotes = notes
                .Where(n => IsAfter(n.CreatedAt, cutoffDt) &&
                            !string.Equals(n.AuthorId ?? n.Author?.Id, userId, StringComparison.OrdinalIgnoreCase))
                .ToList();

            var latestNote = notes.Count > 0 ? ToNotePreview(notes[^1], usersMap) : null;

            if (isCreatedNew)
            {
                string kind, eventSummary;
                if (inAbsentia)
                {
                    kind = "assigned_in_absentia";
                    eventSummary = $"Assigned while you were absent: {raw.Title}";
                }
                else if (isCarried)
                {
                    kind = "carried_forward";
                    eventSummary = $"Carried forward: {raw.Title}";
                }
                else
                {
                    kind = "new_assignment";
                    eventSummary = $"New commitment: {raw.Title}";
                }

                whatsNew.Add(new WhatsNewEventDto
                {
                    Kind = kind,
                    Timestamp = createdAt ?? nowUtc.ToString("O"),
                    Summary = eventSummary,
                    Detail = JoinNonEmpty(raw.SeriesName, raw.TopicTitle),
                    ActionItemId = itemId,
                    ProposalId = null,
                    MinutesId = raw.MinutesId,
                    SeriesName = raw.SeriesName,
                });
            }

            foreach (var nn in newNotes)
            {
                var preview = ToNotePreview(nn, usersMap)!;
                whatsNew.Add(new WhatsNewEventDto
                {
                    Kind = "new_note",
                    Timestamp = preview.CreatedAt ?? nowUtc.ToString("O"),
                    Summary = $"New note from {preview.AuthorName} on: {raw.Title}",
                    Detail = preview.Text,
                    ActionItemId = itemId,
                    ProposalId = null,
                    MinutesId = raw.MinutesId,
                    SeriesName = raw.SeriesName,
                });
            }

            var urgency = ClassifyUrgency(raw.DueDate, todayDate);
            remindersByItem.TryGetValue(itemId, out var activeRem);

            var enriched = new EnrichedOpenItemDto
            {
                Id = itemId,
                Title = raw.Title,
                ResponsibleId = raw.ResponsibleId,
                ResponsibleName = userProfile.DisplayName,
                DueDate = raw.DueDate,
                Priority = raw.Priority is >= 1 and <= 5 ? raw.Priority : 3,
                Status = string.IsNullOrWhiteSpace(raw.Status) ? "Open" : raw.Status,
                AssignedInAbsentia = inAbsentia,
                IsCarriedForward = isCarried,
                SourceActionItemId = sourceId,
                SeriesId = raw.SeriesId,
                SeriesName = raw.SeriesName,
                MinutesId = raw.MinutesId,
                TopicTitle = raw.TopicTitle,
                CreatedAt = createdAt,
                UpdatedAt = updatedAt,
                Urgency = urgency,
                IsNew = isCreatedNew || newNotes.Count > 0,
                NewNotesCount = newNotes.Count,
                LatestNote = latestNote,
                Labels = labels,
                ActiveReminder = activeRem,
            };

            switch (urgency)
            {
                case "overdue": buckets.Overdue.Add(enriched); break;
                case "dueToday": buckets.DueToday.Add(enriched); break;
                case "dueThisWeek": buckets.DueThisWeek.Add(enriched); break;
                case "onTrack": buckets.OnTrack.Add(enriched); break;
                default: buckets.NoDate.Add(enriched); break;
            }

            itemIndex[itemId] = new ReminderContext(
                itemId, raw.Title, enriched.Status, raw.DueDate, raw.SeriesName, raw.MinutesId, userProfile.DisplayName);
        }

        // ── 2. Watched Follow-Up Items ────────────────────────────
        var watchingList = new List<WatchedBriefingItemDto>();
        foreach (var w in watches)
        {
            var aid = w.ActionItemId;
            DocketActionItemDto? detail = null;
            var inaccessible = false;

            try
            {
                detail = await docketClient.GetActionItemAsync(aid, actingUserId: userId, ct: ct);
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "Watched item {ActionItemId} unavailable for user {UserId}.", aid, userId);
                inaccessible = true;
            }

            var seriesName = w.SeriesName;
            var topicTitle = w.TopicTitle;
            var minutesId = w.MinutesId;

            if (detail is not null && (string.IsNullOrWhiteSpace(seriesName) || string.IsNullOrWhiteSpace(topicTitle) || string.IsNullOrWhiteSpace(minutesId)))
            {
                try
                {
                    var hist = await docketClient.GetActionItemHistoryAsync(aid, actingUserId: userId, ct: ct);
                    if (hist.Count > 0)
                    {
                        var curNode = hist.FirstOrDefault(n => string.Equals(n.Id, aid, StringComparison.OrdinalIgnoreCase)) ?? hist[^1];
                        seriesName ??= curNode.SeriesName;
                        topicTitle ??= curNode.TopicTitle;
                        minutesId ??= curNode.MinutesId;
                    }
                }
                catch
                {
                    // best effort metadata enrichment
                }
            }

            remindersByItem.TryGetValue(aid, out var watchRem);

            if (inaccessible || detail is null)
            {
                watchingList.Add(new WatchedBriefingItemDto
                {
                    ActionItemId = aid,
                    Title = "(Item unavailable or access removed)",
                    Status = "Unknown",
                    OwnerId = null,
                    OwnerName = "Unknown",
                    DueDate = null,
                    Priority = 3,
                    Urgency = "noDate",
                    SeriesId = w.SeriesId,
                    SeriesName = seriesName,
                    TopicTitle = topicTitle,
                    MinutesId = minutesId,
                    WatchNote = w.Note,
                    LatestNote = null,
                    HasUpdate = false,
                    Inaccessible = true,
                    ActiveReminder = watchRem,
                });
                continue;
            }

            var ownerId = detail.ResponsibleId;
            var ownerName = (ownerId is not null && usersMap.TryGetValue(ownerId, out var ownerUser) ? ownerUser.DisplayName : null)
                ?? (ownerId is not null ? ShortId(ownerId) : "Unassigned");

            var liveStatus = string.IsNullOrWhiteSpace(detail.Status) ? "Open" : detail.Status;
            var notes = detail.Notes ?? [];
            var latestNote = notes.Count > 0 ? ToNotePreview(notes[^1], usersMap) : null;
            var updatedAt = detail.UpdatedAt ?? detail.CreatedAt;

            var statusChanged = !string.IsNullOrWhiteSpace(w.LastKnownStatus)
                && !string.Equals(liveStatus, w.LastKnownStatus, StringComparison.Ordinal)
                && (firstVisit || IsAfter(updatedAt, cutoffDt));

            var newWatchNotes = notes
                .Where(n => IsAfter(n.CreatedAt, cutoffDt)
                            && !string.Equals(n.AuthorId ?? n.Author?.Id, userId, StringComparison.OrdinalIgnoreCase)
                            && !itemIndex.ContainsKey(aid))
                .ToList();

            if (statusChanged)
            {
                whatsNew.Add(new WhatsNewEventDto
                {
                    Kind = "watched_status_change",
                    Timestamp = updatedAt ?? nowUtc.ToString("O"),
                    Summary = $"{ownerName} updated '{detail.Title}' to {liveStatus}",
                    Detail = w.Note ?? JoinNonEmpty(seriesName, topicTitle),
                    ActionItemId = aid,
                    ProposalId = null,
                    MinutesId = minutesId,
                    SeriesName = seriesName,
                });
            }

            foreach (var nn in newWatchNotes)
            {
                var preview = ToNotePreview(nn, usersMap)!;
                whatsNew.Add(new WhatsNewEventDto
                {
                    Kind = "new_note",
                    Timestamp = preview.CreatedAt ?? nowUtc.ToString("O"),
                    Summary = $"Note from {preview.AuthorName} on watched item: {detail.Title}",
                    Detail = preview.Text,
                    ActionItemId = aid,
                    ProposalId = null,
                    MinutesId = minutesId,
                    SeriesName = seriesName,
                });
            }

            watchingList.Add(new WatchedBriefingItemDto
            {
                ActionItemId = aid,
                Title = detail.Title,
                Status = liveStatus,
                OwnerId = ownerId,
                OwnerName = ownerName,
                DueDate = detail.DueDate,
                Priority = detail.Priority is >= 1 and <= 5 ? detail.Priority : 3,
                Urgency = ClassifyUrgency(detail.DueDate, todayDate),
                SeriesId = w.SeriesId,
                SeriesName = seriesName,
                TopicTitle = topicTitle,
                MinutesId = minutesId,
                WatchNote = w.Note,
                LatestNote = latestNote,
                HasUpdate = statusChanged || newWatchNotes.Count > 0,
                Inaccessible = false,
                ActiveReminder = watchRem,
            });

            if (!itemIndex.ContainsKey(aid))
            {
                itemIndex[aid] = new ReminderContext(
                    aid, detail.Title, liveStatus, detail.DueDate, seriesName, minutesId, ownerName);
            }
        }

        // ── 3. Pending Review Proposals ───────────────────────────
        var pendingProposals = new List<PendingProposalSummaryDto>();
        foreach (var p in pendingProposalsRaw)
        {
            var acceptedItems = p.Review.Items.Where(it => it.Accepted).ToList();
            var unresolvedCount = acceptedItems.Count(it =>
                it.MatchAction != "update_existing" && string.IsNullOrWhiteSpace(it.ResponsibleId));
            var meetingName = string.IsNullOrWhiteSpace(p.Extraction.MeetingName)
                ? "Untitled Meeting"
                : p.Extraction.MeetingName!;
            var isNewProp = firstVisit || IsAfter(p.CreatedAt, cutoffDt);

            pendingProposals.Add(new PendingProposalSummaryDto
            {
                Id = p.Id,
                MeetingName = meetingName,
                MeetingDate = p.MeetingDate,
                SourceChannel = p.SourceChannel,
                ItemCount = acceptedItems.Count,
                UnresolvedOwnerCount = unresolvedCount,
                CreatedAt = p.CreatedAt,
                IsNew = isNewProp,
            });

            if (isNewProp)
            {
                whatsNew.Add(new WhatsNewEventDto
                {
                    Kind = "pending_proposal",
                    Timestamp = string.IsNullOrWhiteSpace(p.CreatedAt) ? nowUtc.ToString("O") : p.CreatedAt,
                    Summary = $"Transcript awaiting review: {meetingName} ({acceptedItems.Count} item(s))",
                    Detail = unresolvedCount > 0
                        ? $"{unresolvedCount} unresolved owner(s)"
                        : $"From {p.SourceChannel}",
                    ActionItemId = null,
                    ProposalId = p.Id,
                    MinutesId = null,
                    SeriesName = meetingName,
                });
            }
        }

        // ── 4. Personal Self-Reminders ────────────────────────────
        var dueNow = new List<EnrichedReminderDto>();
        var upcoming = new List<EnrichedReminderDto>();

        foreach (var rem in activeReminders)
        {
            var aid = rem.ActionItemId;
            if (!itemIndex.TryGetValue(aid, out var ctx))
            {
                try
                {
                    var det = await docketClient.GetActionItemAsync(aid, actingUserId: userId, ct: ct);
                    var ownerId = det.ResponsibleId;
                    var ownerName = ownerId is not null && usersMap.TryGetValue(ownerId, out var u) ? u.DisplayName : null;
                    ctx = new ReminderContext(aid, det.Title, det.Status, det.DueDate, null, null, ownerName);
                }
                catch
                {
                    ctx = new ReminderContext(aid, "Action item", null, null, null, null, null);
                }
            }

            var remDate = ParseLocalDate(rem.RemindOn);
            var isDue = remDate is not null && remDate.Value <= todayDate;

            var enrichedRem = new EnrichedReminderDto
            {
                Id = rem.Id,
                UserId = rem.UserId,
                ActionItemId = rem.ActionItemId,
                RemindOn = rem.RemindOn,
                Note = rem.Note,
                Status = rem.Status,
                CreatedAt = rem.CreatedAt,
                UpdatedAt = rem.UpdatedAt,
                IsDue = isDue,
                ItemTitle = ctx.Title,
                ItemStatus = ctx.Status,
                ItemDueDate = ctx.DueDate,
                SeriesName = ctx.SeriesName,
                MinutesId = ctx.MinutesId,
                OwnerName = ctx.ResponsibleName,
            };

            if (isDue)
            {
                dueNow.Add(enrichedRem);
            }
            else
            {
                upcoming.Add(enrichedRem);
            }
        }

        // Sort whatsNew newest-first deterministically
        whatsNew.Sort((a, b) =>
        {
            var dtA = ParseIsoUtc(a.Timestamp) ?? DateTimeOffset.MinValue;
            var dtB = ParseIsoUtc(b.Timestamp) ?? DateTimeOffset.MinValue;
            return dtB.CompareTo(dtA);
        });

        var summary = new BriefingSummaryDto
        {
            NewCount = whatsNew.Count,
            OverdueCount = buckets.Overdue.Count,
            DueTodayCount = buckets.DueToday.Count,
            DueThisWeekCount = buckets.DueThisWeek.Count,
            OpenCount = rawOpenItems.Count,
            InAbsentiaCount = inAbsentiaCount,
            PendingProposalCount = pendingProposals.Count,
            DueReminderCount = dueNow.Count,
            WatchedCount = watchingList.Count,
        };

        return new WhatsNewBriefingDto
        {
            SchemaVersion = "1.0",
            GeneratedAt = nowUtc.ToString("O"),
            Today = todayDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
            User = new BriefingUserDto
            {
                Id = string.IsNullOrWhiteSpace(userProfile.Id) ? userId : userProfile.Id,
                DisplayName = string.IsNullOrWhiteSpace(userProfile.DisplayName) ? ShortId(userId) : userProfile.DisplayName,
                Email = userProfile.Email,
            },
            LastCheckedAt = lastCheckedStr,
            Summary = summary,
            WhatsNew = whatsNew,
            Reminders = new BriefingRemindersDto
            {
                DueNow = dueNow,
                Upcoming = upcoming,
            },
            PendingProposals = pendingProposals,
            MyItems = buckets,
            Watching = watchingList,
        };
    }
}
