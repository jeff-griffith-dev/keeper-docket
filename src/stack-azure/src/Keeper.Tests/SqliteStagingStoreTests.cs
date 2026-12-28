using FluentAssertions;
using Keeper.Core.Models;
using Keeper.Infrastructure.Persistence;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Xunit;

namespace Keeper.Tests;

public sealed class SqliteStagingStoreTests
{
    private sealed class TestDbFactory(string connectionString) : IDbContextFactory<KeeperDbContext>
    {
        public KeeperDbContext CreateDbContext()
        {
            var opts = new DbContextOptionsBuilder<KeeperDbContext>()
                .UseSqlite(connectionString)
                .Options;
            return new KeeperDbContext(opts);
        }
    }

    private static async Task<(SqliteStagingStore Store, string DbPath)> CreateStoreAsync(string? existingPath = null)
    {
        var dbPath = existingPath ?? Path.Combine(Path.GetTempPath(), $"keeper-test-{Guid.NewGuid():N}.db");
        var factory = new TestDbFactory($"Data Source={dbPath}");
        await using (var db = factory.CreateDbContext())
        {
            await db.Database.EnsureCreatedAsync();
        }
        return (new SqliteStagingStore(factory), dbPath);
    }

    private static void TryDelete(string dbPath)
    {
        SqliteConnection.ClearAllPools();
        foreach (var path in new[] { dbPath, $"{dbPath}-wal", $"{dbPath}-shm" })
        {
            if (File.Exists(path))
            {
                try { File.Delete(path); } catch { /* best effort */ }
            }
        }
    }

    [Fact]
    public async Task Proposal_PersistsAcrossStoreRestart_AndSupportsLifecycle()
    {
        var (store1, dbPath) = await CreateStoreAsync();
        try
        {
            var extraction = new ExtractionResult
            {
                MeetingName = "Bridge Project Kickoff",
                MeetingDate = "2026-02-26",
                Topics =
                [
                    new ExtractedTopic
                    {
                        Title = "Structural Assessment",
                        Type = "Adhoc",
                        ActionItems =
                        [
                            new ExtractedActionItem
                            {
                                Title = "Lead structural assessment",
                                ResponsibleName = "Sarah",
                                OwnerType = "person",
                                DueDate = "2026-03-15",
                                Priority = 2,
                                AbsentHint = false,
                                EvidenceQuote = "I'll take the lead on the structural assessment.",
                            },
                        ],
                    },
                ],
            };

            var reviewItems = new List<ReviewItemDto>
            {
                new()
                {
                    Id = "ri-1",
                    Accepted = true,
                    TopicTitle = "Structural Assessment",
                    TopicType = "Adhoc",
                    Title = "Lead structural assessment",
                    ResponsibleName = "Sarah",
                    OwnerType = "person",
                    ResponsibleId = "u-sarah",
                    DueDate = "2026-03-15",
                    Priority = 2,
                    EvidenceQuote = "I'll take the lead on the structural assessment.",
                    MatchAction = "create_new",
                },
            };

            var created = await store1.CreateProposalAsync(
                "teams",
                "raw transcript",
                extraction,
                reviewItems,
                meetingDate: "2026-02-26",
                seriesId: "s-1",
                channelRef: "conv-1:act-1");

            created.Status.Should().Be("pending_review");
            created.SourceChannel.Should().Be("teams");
            created.Review.Items.Should().HaveCount(1);

            // Simulate process restart with a brand new store instance on the same SQLite file
            var (store2, _) = await CreateStoreAsync(dbPath);
            var reloaded = await store2.GetProposalAsync(created.Id);
            reloaded.Should().NotBeNull();
            reloaded!.Extraction.MeetingName.Should().Be("Bridge Project Kickoff");
            reloaded.Review.Items[0].ResponsibleId.Should().Be("u-sarah");

            // Discard and verify subsequent edit throws InvalidOperationException
            var discarded = await store2.DiscardProposalAsync(created.Id);
            discarded!.Status.Should().Be("discarded");

            var editAct = () => store2.UpdateProposalAsync(created.Id, seriesId: "s-2", setSeriesId: true);
            await editAct.Should().ThrowAsync<InvalidOperationException>();
        }
        finally
        {
            TryDelete(dbPath);
        }
    }

    [Fact]
    public async Task PersonalState_PersistsAcrossStoreRestart()
    {
        var (store1, dbPath) = await CreateStoreAsync();
        try
        {
            await store1.AckBriefingAsync("u-priya", "2026-12-27T15:00:00+00:00");
            await store1.AddWatchAsync("u-priya", "ai-1", note: "Wait for proof", lastKnownStatus: "Open", seriesName: "Bridge");
            var rem1 = await store1.UpsertReminderAsync("u-priya", "ai-1", "2026-12-28", "Ping Joe");
            // Upsert on same (user, item) updates existing active reminder
            var rem2 = await store1.UpsertReminderAsync("u-priya", "ai-1", "2026-12-29", "Ping Joe tomorrow");
            rem2.Id.Should().Be(rem1.Id);
            rem2.RemindOn.Should().Be("2026-12-29");

            var (store2, _) = await CreateStoreAsync(dbPath);
            (await store2.GetLastCheckedAtAsync("u-priya")).Should().Be("2026-12-27T15:00:00+00:00");
            var watches = await store2.ListWatchesAsync("u-priya");
            watches.Should().ContainSingle(w => w.ActionItemId == "ai-1" && w.Note == "Wait for proof");

            var reminders = await store2.ListRemindersAsync("u-priya");
            reminders.Should().ContainSingle(r => r.Id == rem1.Id && r.RemindOn == "2026-12-29");

            var dismissed = await store2.DismissReminderAsync("u-priya", rem1.Id);
            dismissed!.Status.Should().Be("dismissed");
            (await store2.ListRemindersAsync("u-priya")).Should().BeEmpty();
            (await store2.ListRemindersAsync("u-priya", includeDismissed: true)).Should().HaveCount(1);

            (await store2.RemoveWatchAsync("u-priya", "ai-1")).Should().BeTrue();
            (await store2.RemoveWatchAsync("u-priya", "ai-1")).Should().BeFalse();
        }
        finally
        {
            TryDelete(dbPath);
        }
    }

    [Fact]
    public async Task UpsertReminder_RejectsInvalidDateFormat()
    {
        var (store, dbPath) = await CreateStoreAsync();
        try
        {
            var act = () => store.UpsertReminderAsync("u-priya", "ai-1", "12/28/2026");
            await act.Should().ThrowAsync<ArgumentException>();
        }
        finally
        {
            TryDelete(dbPath);
        }
    }
}
