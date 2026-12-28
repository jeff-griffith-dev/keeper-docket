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

public sealed class TeamsIntakeTests
{
    private sealed class StubExtractor(Func<string, ExtractionResult> fn) : ICommitmentExtractor
    {
        public Task<ExtractionResult> ExtractCommitmentsAsync(string transcript, string? meetingDate = null, CancellationToken ct = default)
            => Task.FromResult(fn(transcript));
    }

    private sealed class TeamsTestFactory(
        string dbPath,
        CommitAndProposalApiTests.FakeDocketClient fakeDocket,
        Func<string, ExtractionResult> extractFn)
        : WebApplicationFactory<Program>
    {
        protected override void ConfigureWebHost(IWebHostBuilder builder)
        {
            builder.UseEnvironment("Testing");
            builder.UseSetting("KEEPER_STAGING_DB", dbPath);
            builder.UseSetting("KEEPER_WEB_URL", "http://localhost:3001");
            builder.ConfigureServices(services =>
            {
                services.RemoveAll<IDocketClient>();
                services.AddSingleton<IDocketClient>(fakeDocket);
                services.RemoveAll<ICommitmentExtractor>();
                services.AddSingleton<ICommitmentExtractor>(new StubExtractor(extractFn));
            });
        }
    }

    private static StringContent BotActivityJson(string text, string activityId = "act-1", string conversationId = "conv-teams-1")
    {
        var payload = new
        {
            type = "message",
            id = activityId,
            serviceUrl = "http://localhost:3978",
            channelId = "msteams",
            deliveryMode = "expectReplies",
            from = new { id = "user-1", name = "Jeff Griffith" },
            recipient = new { id = "bot-1", name = "Keeper" },
            conversation = new { id = conversationId },
            text,
        };
        return new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");
    }

    private static async Task<string> ReadReplyTextAsync(HttpResponseMessage resp)
    {
        var raw = await resp.Content.ReadAsStringAsync();
        using var doc = JsonDocument.Parse(raw);
        var activities = doc.RootElement.GetProperty("activities");
        return string.Join("\n", activities.EnumerateArray()
            .Select(a => a.TryGetProperty("text", out var t) ? t.GetString() : null)
            .Where(s => !string.IsNullOrEmpty(s)));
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
    public async Task ApiMessages_ShortMessage_ReturnsHelpWithoutStaging()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-teams-{Guid.NewGuid():N}.db");
        var fakeDocket = new CommitAndProposalApiTests.FakeDocketClient();
        await using var factory = new TeamsTestFactory(dbPath, fakeDocket, _ => new ExtractionResult());
        using var client = factory.CreateClient();

        try
        {
            var resp = await client.PostAsync("/api/messages", BotActivityJson("<at>Keeper</at> hello"));
            resp.StatusCode.Should().Be(HttpStatusCode.OK);
            var replyText = await ReadReplyTextAsync(resp);
            replyText.Should().Contain("Paste a meeting transcript");
            replyText.Should().Contain("before anything is written to Docket");

            var proposals = await client.GetFromJsonAsync<List<ProposalDto>>("/proposals", KeeperJson.Default);
            proposals.Should().BeEmpty();
            fakeDocket.CreatedMinutes.Should().BeEmpty();
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }

    [Fact]
    public async Task ApiMessages_LongTranscript_StagesTeamsProposal_RepliesWithReviewLink_AndNeverWritesDocket()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-teams-{Guid.NewGuid():N}.db");
        var fakeDocket = new CommitAndProposalApiTests.FakeDocketClient();
        var expectedExtraction = new ExtractionResult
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
                            EvidenceQuote = "I'll take the lead on the structural assessment and have it done by March 15th.",
                        },
                    ],
                },
            ],
        };

        await using var factory = new TeamsTestFactory(dbPath, fakeDocket, _ => expectedExtraction);
        using var client = factory.CreateClient();

        try
        {
            var transcript = """
                <at>Keeper</at>
                Meeting: Bridge Project Kickoff
                Date: February 26, 2026
                Attendees: Sarah, Bob, Jeff
                Sarah: Welcome everyone. I'll take the lead on the structural assessment and have it done by March 15th.
                Bob: Sounds great, I'll follow up with the city engineer once we have the preliminary numbers ready.
                """;

            var resp = await client.PostAsync("/api/messages", BotActivityJson(transcript, "act-99", "conv-bridge"));
            resp.StatusCode.Should().Be(HttpStatusCode.OK);
            var replyText = await ReadReplyTextAsync(resp);

            replyText.Should().Contain("Staged **1** commitment(s)");
            replyText.Should().Contain("Nothing has been written to Docket yet");
            replyText.Should().Contain("http://localhost:3001/app/review?id=");

            // Verify proposal persisted with sourceChannel = "teams"
            var proposals = await client.GetFromJsonAsync<List<ProposalDto>>("/proposals", KeeperJson.Default);
            proposals.Should().ContainSingle();
            proposals![0].SourceChannel.Should().Be("teams");
            proposals[0].ChannelRef.Should().Be("conv-bridge:act-99");
            proposals[0].Status.Should().Be("pending_review");

            // ADR-008: zero writes to Docket before human confirmation
            fakeDocket.CreatedMinutes.Should().BeEmpty();
            fakeDocket.CreatedItems.Should().BeEmpty();
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }

    [Fact]
    public async Task ApiMessages_ExtractionError_RepliesGracefullyWithoutCrashing()
    {
        var dbPath = Path.Combine(Path.GetTempPath(), $"keeper-teams-{Guid.NewGuid():N}.db");
        var fakeDocket = new CommitAndProposalApiTests.FakeDocketClient();
        await using var factory = new TeamsTestFactory(
            dbPath,
            fakeDocket,
            _ => throw new InvalidOperationException("Azure OpenAI quota exceeded"));
        using var client = factory.CreateClient();

        try
        {
            var longText = new string('x', 240);
            var resp = await client.PostAsync("/api/messages", BotActivityJson(longText));
            resp.StatusCode.Should().Be(HttpStatusCode.OK);
            var replyText = await ReadReplyTextAsync(resp);
            replyText.Should().Contain("Couldn't extract/stage commitments");
            replyText.Should().Contain("Azure OpenAI quota exceeded");
        }
        finally
        {
            CleanupDb(dbPath);
        }
    }
}
