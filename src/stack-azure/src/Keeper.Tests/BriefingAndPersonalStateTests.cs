using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using FluentAssertions;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Serialization;
using Keeper.Core.Services;
using Keeper.Infrastructure.Persistence;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Keeper.Tests;

public sealed class BriefingAndPersonalStateTests
{
    private sealed class FakeBriefingDocketClient : IDocketClient
    {
        public List<DocketUserDto> Users { get; } =
        [
            new() { Id = "u-priya", DisplayName = "Priya Patel", Email = "priya@example.com" },
            new() { Id = "u-jeff", DisplayName = "Jeff Griffith", Email = "jeff@example.com" },
            new() { Id = "u-joe", DisplayName = "Joe Rivera", Email = "joe@example.com" },
        ];

        public Dictionary<string, List<DocketOpenItemDto>> OpenItemsByUser { get; } = new()
        {
            ["u-priya"] = [],
            ["u-jeff"] = [],
            ["u-joe"] = [],
        };

        public Dictionary<string, DocketActionItemDto> ItemsById { get; } = new();
        public Dictionary<string, List<DocketHistoryNodeDto>> HistoryById { get; } = new();
        public HashSet<string> ForbiddenItems { get; } = [];

        public Task<List<DocketUserDto>> ListUsersAsync(string? email = null, string? q = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(Users);

        public Task<DocketUserDto> GetUserAsync(string userId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(Users.First(u => u.Id == userId));

        public Task<List<DocketOpenItemDto>> GetOpenItemsAsync(string userId, string? seriesId = null, string? project = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(OpenItemsByUser.TryGetValue(userId, out var list) ? list : []);

        public Task<List<DocketSeriesDto>> ListSeriesAsync(string? status = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(new List<DocketSeriesDto>());

        public Task<List<DocketMinutesSummaryDto>> ListMinutesForSeriesAsync(string seriesId, string? status = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(new List<DocketMinutesSummaryDto>());

        public Task<DocketMinutesDetailDto> GetMinutesAsync(string minutesId, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();

        public Task<DocketMinutesDetailDto?> GetDraftMinutesAsync(string seriesId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult<DocketMinutesDetailDto?>(null);

        public Task<DocketMinutesDetailDto> CreateMinutesAsync(string seriesId, string scheduledFor, string? globalNote = null, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();

        public Task<DocketTopicDto> CreateTopicAsync(string minutesId, string title, string topicType = "Adhoc", string? responsibleId = null, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();

        public Task<DocketActionItemDto> GetActionItemAsync(string actionItemId, string? actingUserId = null, CancellationToken ct = default)
        {
            if (ForbiddenItems.Contains(actionItemId))
            {
                throw new HttpRequestException("403 Forbidden", null, HttpStatusCode.Forbidden);
            }
            return Task.FromResult(ItemsById[actionItemId]);
        }

        public Task<List<DocketHistoryNodeDto>> GetActionItemHistoryAsync(string actionItemId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(HistoryById.TryGetValue(actionItemId, out var hist) ? hist : []);

        public Task<DocketActionItemDto> CreateActionItemAsync(string topicId, CreateActionItemRequest request, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();

        public Task<DocketActionItemDto> UpdateActionItemAsync(string actionItemId, UpdateActionItemRequest request, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();

        public Task<DocketNoteDto> AppendNoteAsync(string actionItemId, string text, string? actingUserId = null, CancellationToken ct = default)
            => throw new NotImplementedException();
    }

    private sealed class TestDbFactory(string connectionString) : IDbContextFactory<KeeperDbContext>
    {
        public KeeperDbContext CreateDbContext()
            => new(new DbContextOptionsBuilder<KeeperDbContext>().UseSqlite(connectionString).Options);
    }

    private sealed class BriefingTestFactory(string dbPath, FakeBriefingDocketClient fakeDocket)
        : WebApplicationFactory<Program>
    {
        protected override void ConfigureWebHost(IWebHostBuilder builder)
        {
            builder.UseEnvironment("Testing");
            builder.UseSetting("KEEPER_STAGING_DB", dbPath);
            builder.ConfigureServices(services =>
            {
                services.RemoveAll<IDocketClient>();
                services.AddSingleton<IDocketClient>(fakeDocket);
            });
        }
    }

    private static string ResolveWhatsNewSchemaPath()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            var candidate = Path.Combine(dir.FullName, "src", "core", "prompts", "whats_new.v1.schema.json");
            if (File.Exists(candidate)) return candidate;
            dir = dir.Parent;
        }
        throw new FileNotFoundException("Could not find src/core/prompts/whats_new.v1.schema.json");
    }

    private static void CleanupDb(string dbPath)
    {
        SqliteConnection.ClearAllPools();
        foreach (var path in new[] { dbPath, $"{dbPath}-wal", $"{dbPath}-shm" })
        {
            if (File.Exists(path))
            {
                try { File.Delete(path); } catch { }
            }
        }
    }

    [Fact]
    public void ClassifyUrgency_UsesStrictLocalDates()
    {
        var today = new DateOnly(2026, 12, 27);
        BriefingService.ClassifyUrgency("2026-12-26", today).Should().Be("overdue");
        BriefingService.ClassifyUrgency("2026-12-27", today).Should().Be("dueToday");
        BriefingService.ClassifyUrgency("2027-01-03", today).Should().Be("dueThisWeek");
        BriefingService.ClassifyUrgency("2027-01-04", today).Should().Be("onTrack");
        BriefingService.ClassifyUrgency(null, today).Should().Be("noDate");
    }

    [Fact]
    public void ParseIsoUtc_HandlesDotNetSevenDigitsAndZ()
    {
        var dt = BriefingService.ParseIsoUtc("2026-12-27T15:30:45.1234567Z");
        dt.Should().NotBeNull();
        dt!.Value.UtcDateTime.Year.Should().Be(2026);
        dt.Value.UtcDateTime.Hour.Should().Be(15);
    }

    [Fact]
    public async Task BuildBriefing_MatchesSchemaContract_Deltas_Absentia_Watches_Reminders_AndAck()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-brief-{Guid.NewGuid():N}.db");
        var factory = new TestDbFactory($"Data Source={dbPath}");
        await using (var db = factory.CreateDbContext())
        {
            await db.Database.EnsureCreatedAsync();
        }

        try
        {
            var store = new SqliteStagingStore(factory);
            var fake = new FakeBriefingDocketClient();

            fake.OpenItemsByUser["u-priya"] =
            [
                new()
                {
                    Id = "ai-absent",
                    Title = "Review foundation drawings",
                    ResponsibleId = "u-priya",
                    DueDate = "2026-12-26",
                    Priority = 1,
                    Status = "Open",
                    AssignedInAbsentia = true,
                    SeriesId = "s-1",
                    SeriesName = "Bridge Project",
                    MinutesId = "m-1",
                    TopicTitle = "Foundation",
                    CreatedAt = "2026-12-26T18:00:00Z",
                },
                new()
                {
                    Id = "ai-carried",
                    Title = "Confirm print vendor",
                    ResponsibleId = "u-priya",
                    DueDate = "2026-12-27",
                    Priority = 2,
                    Status = "Open",
                    AssignedInAbsentia = false,
                    SeriesId = "s-1",
                    SeriesName = "Bridge Project",
                    MinutesId = "m-2",
                    TopicTitle = "Logistics",
                    CreatedAt = "2026-12-27T10:00:00Z",
                },
                new()
                {
                    Id = "ai-nodate",
                    Title = "Check archive policy",
                    ResponsibleId = "u-priya",
                    DueDate = null,
                    Priority = 4,
                    Status = "Open",
                    AssignedInAbsentia = false,
                    SeriesId = "s-1",
                    SeriesName = "Bridge Project",
                    MinutesId = "m-1",
                    TopicTitle = "Ops",
                    CreatedAt = "2026-12-10T10:00:00Z",
                },
            ];

            fake.ItemsById["ai-absent"] = new DocketActionItemDto
            {
                Id = "ai-absent",
                Title = "Review foundation drawings",
                ResponsibleId = "u-priya",
                Status = "Open",
                Notes =
                [
                    new DocketNoteDto
                    {
                        Id = "n-1",
                        Text = "Please look at sheet 3",
                        Phase = "post-meeting",
                        AuthorId = "u-jeff",
                        CreatedAt = "2026-12-27T11:00:00Z",
                    },
                ],
            };
            fake.ItemsById["ai-carried"] = new DocketActionItemDto
            {
                Id = "ai-carried",
                Title = "Confirm print vendor",
                ResponsibleId = "u-priya",
                Status = "Open",
                SourceActionItemId = "ai-prev",
            };
            fake.ItemsById["ai-nodate"] = new DocketActionItemDto
            {
                Id = "ai-nodate",
                Title = "Check archive policy",
                ResponsibleId = "u-priya",
                Status = "Open",
            };
            fake.ItemsById["ai-joe"] = new DocketActionItemDto
            {
                Id = "ai-joe",
                Title = "Deliver structural proof",
                ResponsibleId = "u-joe",
                DueDate = "2026-12-29",
                Priority = 2,
                Status = "Done",
                UpdatedAt = "2026-12-27T11:30:00Z",
            };

            await store.AddWatchAsync("u-priya", "ai-joe", note: "Blocking my handoff", lastKnownStatus: "Open", seriesName: "Bridge Project");
            await store.UpsertReminderAsync("u-priya", "ai-absent", "2026-12-27", "Check before noon");
            await store.UpsertReminderAsync("u-priya", "ai-joe", "2026-12-30", "Follow up if silent");
            await store.CreateProposalAsync(
                "teams",
                "transcript",
                new ExtractionResult { MeetingName = "Weekly Sync", MeetingDate = "2026-12-27" },
                [new ReviewItemDto { Id = "r-1", Accepted = true, Title = "Send update", ResponsibleId = null, MatchAction = "create_new" }]);

            var service = new BriefingService(store, fake, NullLogger<BriefingService>.Instance);
            var now = new DateTimeOffset(2026, 12, 27, 12, 0, 0, TimeSpan.Zero);
            var res = await service.BuildBriefingAsync("u-priya", todayParam: "2026-12-27", now: now);

            // Validate against canonical src/core/prompts/whats_new.v1.schema.json
            var schemaJson = JsonDocument.Parse(await File.ReadAllTextAsync(ResolveWhatsNewSchemaPath()));
            var payloadJson = JsonDocument.Parse(JsonSerializer.Serialize(res, KeeperJson.Default));
            var root = payloadJson.RootElement;

            foreach (var reqKey in schemaJson.RootElement.GetProperty("required").EnumerateArray())
            {
                root.TryGetProperty(reqKey.GetString()!, out _).Should().BeTrue($"missing required key {reqKey.GetString()}");
            }

            var allowedKinds = schemaJson.RootElement
                .GetProperty("properties").GetProperty("whatsNew")
                .GetProperty("items").GetProperty("properties").GetProperty("kind")
                .GetProperty("enum").EnumerateArray().Select(e => e.GetString()!).ToHashSet();

            res.SchemaVersion.Should().Be("1.0");
            res.User.DisplayName.Should().Be("Priya Patel");
            res.Summary.OverdueCount.Should().Be(1);
            res.Summary.DueTodayCount.Should().Be(1);
            res.Summary.OpenCount.Should().Be(3);
            res.Summary.InAbsentiaCount.Should().Be(1);
            res.Summary.PendingProposalCount.Should().Be(1);
            res.Summary.DueReminderCount.Should().Be(1);
            res.Summary.WatchedCount.Should().Be(1);

            var kinds = res.WhatsNew.Select(e => e.Kind).ToHashSet();
            kinds.Should().BeSubsetOf(allowedKinds);
            kinds.Should().BeEquivalentTo(["assigned_in_absentia", "carried_forward", "new_note", "watched_status_change", "pending_proposal"]);

            res.Reminders.DueNow.Should().ContainSingle();
            res.Reminders.Upcoming.Should().ContainSingle();
            res.Watching[0].HasUpdate.Should().BeTrue();
            res.Watching[0].OwnerName.Should().Be("Joe Rivera");

            // After Mark Caught Up (ack after all timestamps), newCount drops to 0
            await store.AckBriefingAsync("u-priya", "2099-01-01T00:00:00+00:00");
            var resAfter = await service.BuildBriefingAsync("u-priya", todayParam: "2026-12-27", now: now);
            resAfter.Summary.NewCount.Should().Be(0);
            resAfter.WhatsNew.Should().BeEmpty();
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }

    [Fact]
    public async Task InaccessibleWatchedItem_DegradesGracefully()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-brief-{Guid.NewGuid():N}.db");
        var factory = new TestDbFactory($"Data Source={dbPath}");
        await using (var db = factory.CreateDbContext())
        {
            await db.Database.EnsureCreatedAsync();
        }

        try
        {
            var store = new SqliteStagingStore(factory);
            var fake = new FakeBriefingDocketClient();
            fake.ForbiddenItems.Add("ai-secret");
            await store.AddWatchAsync("u-priya", "ai-secret", note: "Old series");

            var service = new BriefingService(store, fake, NullLogger<BriefingService>.Instance);
            var res = await service.BuildBriefingAsync("u-priya", todayParam: "2026-12-27");

            res.Watching.Should().ContainSingle();
            res.Watching[0].Inaccessible.Should().BeTrue();
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }

    [Fact]
    public async Task BriefingHttpRoutes_SupportActingUserHeader_Watches_Reminders_AndAck()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-brief-http-{Guid.NewGuid():N}.db");
        var fake = new FakeBriefingDocketClient();
        fake.ItemsById["ai-joe"] = new DocketActionItemDto
        {
            Id = "ai-joe",
            Title = "Deliver spec",
            ResponsibleId = "u-joe",
            Status = "Open",
            DueDate = "2026-12-29",
        };

        await using var factory = new BriefingTestFactory(dbPath, fake);
        using var client = factory.CreateClient();
        client.DefaultRequestHeaders.Add("X-Dev-User-Id", "u-priya");

        try
        {
            // Watch an item (captures live status from Docket)
            var watchResp = await client.PostAsJsonAsync("/watches", new { actionItemId = "ai-joe", note = "Need before review" });
            watchResp.StatusCode.Should().Be(HttpStatusCode.Created);
            var watch = await watchResp.Content.ReadFromJsonAsync<WatchedItemDto>(KeeperJson.Default);
            watch!.LastKnownStatus.Should().Be("Open");

            // Create reminder
            var remResp = await client.PostAsJsonAsync("/reminders", new { actionItemId = "ai-joe", remindOn = "2026-12-27", note = "Ping Joe" });
            remResp.StatusCode.Should().Be(HttpStatusCode.Created);
            var rem = await remResp.Content.ReadFromJsonAsync<ReminderDto>(KeeperJson.Default);

            // GET /whats-new
            var wnResp = await client.GetAsync("/whats-new?today=2026-12-27");
            wnResp.StatusCode.Should().Be(HttpStatusCode.OK);
            var wn = await wnResp.Content.ReadFromJsonAsync<WhatsNewBriefingDto>(KeeperJson.Default);
            wn!.User.Id.Should().Be("u-priya");
            wn.Summary.WatchedCount.Should().Be(1);
            wn.Summary.DueReminderCount.Should().Be(1);

            // POST /whats-new/ack
            var ackResp = await client.PostAsync("/whats-new/ack", null);
            ackResp.StatusCode.Should().Be(HttpStatusCode.OK);

            // Dismiss reminder & remove watch
            var delRem = await client.DeleteAsync($"/reminders/{rem!.Id}");
            delRem.StatusCode.Should().Be(HttpStatusCode.OK);

            var delWatch = await client.DeleteAsync("/watches/ai-joe");
            delWatch.StatusCode.Should().Be(HttpStatusCode.NoContent);

            var delMissing = await client.DeleteAsync("/watches/ai-joe");
            delMissing.StatusCode.Should().Be(HttpStatusCode.NotFound);
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }
}
