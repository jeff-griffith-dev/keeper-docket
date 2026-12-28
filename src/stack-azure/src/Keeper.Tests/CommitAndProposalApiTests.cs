using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using FluentAssertions;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Serialization;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Xunit;

namespace Keeper.Tests;

public sealed class CommitAndProposalApiTests
{
    public sealed class FakeDocketClient : IDocketClient
    {
        public List<DocketUserDto> Users { get; set; } =
        [
            new() { Id = "u-sarah", DisplayName = "Sarah Lee", Email = "sarah@example.com" },
            new() { Id = "u-priya", DisplayName = "Priya Patel", Email = "priya@example.com" },
        ];
        public List<DocketSeriesDto> Series { get; set; } =
        [
            new() { Id = "s-bridge", Name = "Bridge Project", Status = "Active" },
        ];
        public DocketMinutesDetailDto? DraftMinutes { get; set; }
        public List<(string SeriesId, string ScheduledFor)> CreatedMinutes { get; } = [];
        public List<(string MinutesId, string Title, string Type)> CreatedTopics { get; } = [];
        public List<(string TopicId, CreateActionItemRequest Request)> CreatedItems { get; } = [];
        public List<(string ActionItemId, UpdateActionItemRequest Request)> UpdatedItems { get; } = [];
        public List<(string ActionItemId, string Text)> AppendedNotes { get; } = [];

        public Task<List<DocketUserDto>> ListUsersAsync(string? email = null, string? q = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(Users);

        public Task<DocketUserDto> GetUserAsync(string userId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(Users.First(u => u.Id == userId));

        public Task<List<DocketOpenItemDto>> GetOpenItemsAsync(string userId, string? seriesId = null, string? project = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(new List<DocketOpenItemDto>());

        public Task<List<DocketSeriesDto>> ListSeriesAsync(string? status = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(Series);

        public Task<List<DocketMinutesSummaryDto>> ListMinutesForSeriesAsync(string seriesId, string? status = null, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(DraftMinutes is null ? new List<DocketMinutesSummaryDto>() : [new() { Id = DraftMinutes.Id, SeriesId = seriesId, Status = "Draft" }]);

        public Task<DocketMinutesDetailDto> GetMinutesAsync(string minutesId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(DraftMinutes!);

        public Task<DocketMinutesDetailDto?> GetDraftMinutesAsync(string seriesId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(DraftMinutes);

        public Task<DocketMinutesDetailDto> CreateMinutesAsync(string seriesId, string scheduledFor, string? globalNote = null, string? actingUserId = null, CancellationToken ct = default)
        {
            CreatedMinutes.Add((seriesId, scheduledFor));
            var created = new DocketMinutesDetailDto { Id = "m-new-1", SeriesId = seriesId, ScheduledFor = scheduledFor, Status = "Draft" };
            DraftMinutes = created;
            return Task.FromResult(created);
        }

        public Task<DocketTopicDto> CreateTopicAsync(string minutesId, string title, string topicType = "Adhoc", string? responsibleId = null, string? actingUserId = null, CancellationToken ct = default)
        {
            CreatedTopics.Add((minutesId, title, topicType));
            return Task.FromResult(new DocketTopicDto { Id = $"t-{CreatedTopics.Count}", Title = title, Type = topicType });
        }

        public Task<DocketActionItemDto> GetActionItemAsync(string actionItemId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(new DocketActionItemDto { Id = actionItemId, Title = "Existing" });

        public Task<List<DocketHistoryNodeDto>> GetActionItemHistoryAsync(string actionItemId, string? actingUserId = null, CancellationToken ct = default)
            => Task.FromResult(new List<DocketHistoryNodeDto>());

        public Task<DocketActionItemDto> CreateActionItemAsync(string topicId, CreateActionItemRequest request, string? actingUserId = null, CancellationToken ct = default)
        {
            CreatedItems.Add((topicId, request));
            return Task.FromResult(new DocketActionItemDto { Id = $"ai-new-{CreatedItems.Count}", Title = request.Title, ResponsibleId = request.ResponsibleId });
        }

        public Task<DocketActionItemDto> UpdateActionItemAsync(string actionItemId, UpdateActionItemRequest request, string? actingUserId = null, CancellationToken ct = default)
        {
            UpdatedItems.Add((actionItemId, request));
            return Task.FromResult(new DocketActionItemDto { Id = actionItemId, Title = request.Title ?? "Updated" });
        }

        public Task<DocketNoteDto> AppendNoteAsync(string actionItemId, string text, string? actingUserId = null, CancellationToken ct = default)
        {
            AppendedNotes.Add((actionItemId, text));
            return Task.FromResult(new DocketNoteDto { Id = $"n-{AppendedNotes.Count}", Text = text });
        }
    }

    private sealed class StubExtractor(ExtractionResult result) : ICommitmentExtractor
    {
        public Task<ExtractionResult> ExtractCommitmentsAsync(string transcript, string? meetingDate = null, CancellationToken ct = default)
            => Task.FromResult(result);
    }

    private sealed class KeeperTestFactory(string dbPath, FakeDocketClient fakeDocket, ExtractionResult extraction)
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
                services.RemoveAll<ICommitmentExtractor>();
                services.AddSingleton<ICommitmentExtractor>(new StubExtractor(extraction));
            });
        }
    }

    private static ExtractionResult SampleExtraction() => new()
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
                    new ExtractedActionItem
                    {
                        Title = "Review foundation drawings",
                        ResponsibleName = "Priya",
                        OwnerType = "person",
                        DueDate = "2026-03-10",
                        Priority = 3,
                        AbsentHint = true,
                        EvidenceQuote = "Priya isn't here today, let's assign foundation drawings to her.",
                    },
                    new ExtractedActionItem
                    {
                        Title = "Send weekly status reports",
                        ResponsibleName = "Project Manager",
                        OwnerType = "role_or_unknown",
                        DueDate = "2026-02-27",
                        Priority = 3,
                        AbsentHint = false,
                        EvidenceQuote = "Project Manager will send weekly status reports.",
                    },
                ],
            },
        ],
    };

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
    public async Task ProposalLifecycle_NeverWritesBeforeCommit_BlocksUnresolvedOwner_AndCommitsWithProvenanceAndAbsentia()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-api-{Guid.NewGuid():N}.db");
        var fakeDocket = new FakeDocketClient();
        await using var factory = new KeeperTestFactory(dbPath, fakeDocket, SampleExtraction());
        using var client = factory.CreateClient();

        try
        {
            // Health check
            var healthResp = await client.GetAsync("/health");
            healthResp.StatusCode.Should().Be(HttpStatusCode.OK);
            var healthJson = await healthResp.Content.ReadAsStringAsync();
            healthJson.Should().Contain("keeper-azure");

            // Empty transcript returns 400
            var badResp = await client.PostAsJsonAsync("/proposals", new { transcript = "   " });
            badResp.StatusCode.Should().Be(HttpStatusCode.BadRequest);

            // Stage transcript -> 201, zero writes to Docket
            var createResp = await client.PostAsJsonAsync("/proposals", new
            {
                transcript = "Date: February 26, 2026\nSarah: I'll take the lead on the structural assessment.",
                sourceChannel = "web",
            });
            createResp.StatusCode.Should().Be(HttpStatusCode.Created);
            var proposal = await createResp.Content.ReadFromJsonAsync<ProposalDto>(KeeperJson.Default);
            proposal.Should().NotBeNull();
            proposal!.Status.Should().Be("pending_review");
            proposal.SeriesId.Should().Be("s-bridge"); // single Active series auto-selected
            proposal.Review.Items.Should().HaveCount(3);
            proposal.Review.Items[0].ResponsibleId.Should().Be("u-sarah");
            proposal.Review.Items[1].ResponsibleId.Should().Be("u-priya");
            proposal.Review.Items[2].ResponsibleId.Should().BeNull(); // role_or_unknown unresolved

            // ADR-008: Zero writes to Docket before confirmation
            fakeDocket.CreatedMinutes.Should().BeEmpty();
            fakeDocket.CreatedItems.Should().BeEmpty();

            // Commit blocked with 422 while role_or_unknown owner is unresolved
            var blockedCommit = await client.PostAsync($"/proposals/{proposal.Id}/commit", null);
            blockedCommit.StatusCode.Should().Be(HttpStatusCode.UnprocessableEntity);
            fakeDocket.CreatedMinutes.Should().BeEmpty();

            // Reviewer rejects the unresolved item via PATCH
            proposal.Review.Items[2].Accepted = false;
            var patchContent = new StringContent(
                JsonSerializer.Serialize(new { review = proposal.Review }, KeeperJson.Default),
                Encoding.UTF8,
                "application/json");
            var patchResp = await client.PatchAsync($"/proposals/{proposal.Id}", patchContent);
            patchResp.StatusCode.Should().Be(HttpStatusCode.OK);

            // Commit now succeeds -> creates Draft Minutes + 2 items + 2 provenance notes
            var commitResp = await client.PostAsync($"/proposals/{proposal.Id}/commit", null);
            commitResp.StatusCode.Should().Be(HttpStatusCode.OK);

            fakeDocket.CreatedMinutes.Should().ContainSingle(m => m.SeriesId == "s-bridge" && m.ScheduledFor == "2026-02-26T12:00:00+00:00");
            fakeDocket.CreatedItems.Should().HaveCount(2);
            fakeDocket.CreatedItems[0].Request.ResponsibleId.Should().Be("u-sarah");
            fakeDocket.CreatedItems[0].Request.AssignedInAbsentia.Should().BeNull();
            fakeDocket.CreatedItems[1].Request.ResponsibleId.Should().Be("u-priya");
            fakeDocket.CreatedItems[1].Request.AssignedInAbsentia.Should().BeTrue();
            fakeDocket.AppendedNotes.Should().HaveCount(2);
            fakeDocket.AppendedNotes[0].Text.Should().Contain("Extracted from transcript (2026-02-26)");

            // Proposal is now committed; discard must fail with 409
            var discardCommitted = await client.PostAsync($"/proposals/{proposal.Id}/discard", null);
            discardCommitted.StatusCode.Should().Be(HttpStatusCode.Conflict);
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }

    [Fact]
    public async Task Commit_UpdatesExistingCarriedForwardItem_WithoutDuplicating()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-api-{Guid.NewGuid():N}.db");
        var fakeDocket = new FakeDocketClient
        {
            DraftMinutes = new DocketMinutesDetailDto
            {
                Id = "m-draft-2",
                SeriesId = "s-bridge",
                Status = "Draft",
                Topics =
                [
                    new DocketTopicDto
                    {
                        Id = "t-struct",
                        Title = "Structural Assessment",
                        Type = "Recurring",
                        ActionItems =
                        [
                            new DocketActionItemDto
                            {
                                Id = "ai-carried-1",
                                Title = "Lead structural assessment",
                                Status = "Open",
                                ResponsibleId = "u-sarah",
                                Priority = 2,
                            },
                        ],
                    },
                ],
            },
        };

        var singleItemExtraction = new ExtractionResult
        {
            MeetingName = "Bridge Meeting 2",
            MeetingDate = "2026-03-05",
            Topics =
            [
                new ExtractedTopic
                {
                    Title = "Structural Assessment",
                    Type = "Recurring",
                    ActionItems =
                    [
                        new ExtractedActionItem
                        {
                            Title = "Lead structural assessment",
                            ResponsibleName = "Sarah",
                            OwnerType = "person",
                            DueDate = "2026-03-20",
                            Priority = 2,
                            AbsentHint = false,
                            EvidenceQuote = "Structural assessment pushed to March 20.",
                        },
                    ],
                },
            ],
        };

        await using var factory = new KeeperTestFactory(dbPath, fakeDocket, singleItemExtraction);
        using var client = factory.CreateClient();

        try
        {
            var createResp = await client.PostAsJsonAsync("/proposals", new { transcript = "Date: 2026-03-05\nSarah: Structural assessment pushed to March 20." });
            createResp.StatusCode.Should().Be(HttpStatusCode.Created);
            var proposal = await createResp.Content.ReadFromJsonAsync<ProposalDto>(KeeperJson.Default);

            proposal!.Review.Items[0].MatchAction.Should().Be("update_existing");
            proposal.Review.Items[0].MatchedActionItemId.Should().Be("ai-carried-1");

            var commitResp = await client.PostAsync($"/proposals/{proposal.Id}/commit", null);
            commitResp.StatusCode.Should().Be(HttpStatusCode.OK);

            // Reused existing Draft Minutes, updated existing item, created zero duplicate items
            fakeDocket.CreatedMinutes.Should().BeEmpty();
            fakeDocket.CreatedItems.Should().BeEmpty();
            fakeDocket.UpdatedItems.Should().ContainSingle(u => u.ActionItemId == "ai-carried-1" && u.Request.DueDate == "2026-03-20");
            fakeDocket.AppendedNotes.Should().ContainSingle(n => n.ActionItemId == "ai-carried-1");
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }
}
