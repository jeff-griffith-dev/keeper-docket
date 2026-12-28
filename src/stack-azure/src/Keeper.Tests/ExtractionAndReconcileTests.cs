using System.Runtime.CompilerServices;
using FluentAssertions;
using Keeper.Core.Models;
using Keeper.Core.Services;
using Keeper.Infrastructure.AI;
using Microsoft.Extensions.AI;
using Xunit;

namespace Keeper.Tests;

public sealed class ExtractionAndReconcileTests
{
    private sealed class FakeChatClient(params string[] responses) : IChatClient
    {
        private int _callIndex;
        public List<ChatMessage> LastMessages { get; private set; } = [];
        public int CallCount => _callIndex;

        public Task<ChatResponse> GetResponseAsync(
            IEnumerable<ChatMessage> messages,
            ChatOptions? options = null,
            CancellationToken cancellationToken = default)
        {
            LastMessages = messages.ToList();
            var idx = Math.Min(_callIndex++, responses.Length - 1);
            return Task.FromResult(new ChatResponse(new ChatMessage(ChatRole.Assistant, responses[idx])));
        }

        public async IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(
            IEnumerable<ChatMessage> messages,
            ChatOptions? options = null,
            [EnumeratorCancellation] CancellationToken cancellationToken = default)
        {
            await Task.CompletedTask;
            yield break;
        }

        public object? GetService(Type serviceType, object? serviceKey = null) => null;
        public void Dispose() { }
    }

    [Theory]
    [InlineData("Meeting: Bridge\nDate: February 26, 2026\nSarah: Hi", "2026-02-26")]
    [InlineData("Date: 2026-03-05\nNotes", "2026-03-05")]
    [InlineData("Date: March 15th, 2026\nNotes", "2026-03-15")]
    [InlineData("No date header here", null)]
    public void ParseMeetingDateFromTranscript_HandlesExpectedFormats(string transcript, string? expected)
    {
        ExtractionValidator.ParseMeetingDateFromTranscript(transcript).Should().Be(expected);
    }

    [Fact]
    public void ParseAndValidateJson_AcceptsFencedValidPayload_AndRejectsInvalidTopicOrPriority()
    {
        var validJson = """
            ```json
            {
              "meeting_name": "Bridge Project Kickoff",
              "meeting_date": "2026-02-26",
              "topics": [
                {
                  "title": "Structural Assessment",
                  "type": "Adhoc",
                  "action_items": [
                    {
                      "title": "Lead structural assessment",
                      "responsible_name": "Sarah",
                      "owner_type": "person",
                      "due_date": "2026-03-15",
                      "due_date_note": null,
                      "priority": 2,
                      "absent_hint": false,
                      "evidence_quote": "I'll take the lead on the structural assessment."
                    }
                  ]
                }
              ]
            }
            ```
            """;

        var parsed = ExtractionValidator.ParseAndValidateJson(validJson);
        parsed.MeetingName.Should().Be("Bridge Project Kickoff");
        parsed.Topics.Should().ContainSingle();
        parsed.Topics[0].ActionItems[0].Priority.Should().Be(2);

        // Reject invalid TopicType ("Discussion")
        var badTopic = validJson.Replace("\"Adhoc\"", "\"Discussion\"");
        var badTopicAct = () => ExtractionValidator.ParseAndValidateJson(badTopic);
        badTopicAct.Should().Throw<ArgumentException>().WithMessage("*Adhoc*Recurring*");

        // Reject out-of-range priority (0 or 6)
        var badPrio = validJson.Replace("\"priority\": 2", "\"priority\": 6");
        var badPrioAct = () => ExtractionValidator.ParseAndValidateJson(badPrio);
        badPrioAct.Should().Throw<ArgumentException>().WithMessage("*1..5*");
    }

    [Fact]
    public async Task AzureAgentCommitmentExtractor_RunsChatClientAgent_AndValidatesOutput()
    {
        var json = """
            {
              "meeting_name": "Bridge Kickoff",
              "meeting_date": "2026-02-26",
              "topics": [
                {
                  "title": "Permits",
                  "type": "Adhoc",
                  "action_items": [
                    {
                      "title": "Submit permit applications",
                      "responsible_name": "Bob",
                      "owner_type": "person",
                      "due_date": "2026-02-28",
                      "due_date_note": "end of month",
                      "priority": 2,
                      "absent_hint": false,
                      "evidence_quote": "I can handle the permit applications."
                    }
                  ]
                }
              ]
            }
            """;

        var fakeChat = new FakeChatClient(json);
        var promptText = PromptLoader.LoadExtractionSystemPrompt();
        promptText.Should().Contain("meeting_date");
        promptText.Should().Contain("evidence_quote");

        var extractor = new AzureAgentCommitmentExtractor(fakeChat, promptText);
        var result = await extractor.ExtractCommitmentsAsync("Date: February 26, 2026\nBob: I can handle the permit applications.");

        result.MeetingDate.Should().Be("2026-02-26");
        result.Topics[0].ActionItems[0].ResponsibleName.Should().Be("Bob");
        fakeChat.LastMessages.Should().Contain(m => m.Text != null && m.Text.Contains("meeting_date: 2026-02-26"));
    }

    [Fact]
    public async Task AzureAgentCommitmentExtractor_RetriesOnceOnInvalidCalendarDate()
    {
        var badJson = """
            {
              "meeting_name": "Bridge Kickoff",
              "meeting_date": "2026-02-26",
              "topics": [
                {
                  "title": "Permits",
                  "type": "Adhoc",
                  "action_items": [
                    {
                      "title": "Submit permit applications",
                      "responsible_name": "Bob",
                      "owner_type": "person",
                      "due_date": "2026-02-29",
                      "due_date_note": "end of month",
                      "priority": 2,
                      "absent_hint": false,
                      "evidence_quote": "I can handle the permit applications."
                    }
                  ]
                }
              ]
            }
            """;
        var fixedJson = badJson.Replace("2026-02-29", "2026-02-28");

        var fakeChat = new FakeChatClient(badJson, fixedJson);
        var extractor = new AzureAgentCommitmentExtractor(fakeChat, PromptLoader.LoadExtractionSystemPrompt());
        var result = await extractor.ExtractCommitmentsAsync("Date: February 26, 2026\nBob: I can handle the permit applications.");

        fakeChat.CallCount.Should().Be(2);
        result.Topics[0].ActionItems[0].DueDate.Should().Be("2026-02-28");
        fakeChat.LastMessages.Should().Contain(m => m.Text != null && m.Text.Contains("2026-02-29"));
    }

    [Fact]
    public void SummarizeStagedProposal_NeverClaimsWrittenToDocket()
    {
        var extraction = new ExtractionResult
        {
            MeetingName = "Bridge Kickoff",
            MeetingDate = "2026-02-26",
            Topics =
            [
                new ExtractedTopic
                {
                    Title = "Reporting",
                    Type = "Recurring",
                    ActionItems =
                    [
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

        var summary = ExtractionValidator.SummarizeStagedProposal(extraction, "12345678-aaaa-bbbb-cccc-1234567890ab", "http://localhost:3001/app/review?id=12345678");
        summary.Should().Contain("Nothing has been written to Docket yet");
        summary.Should().Contain("Owner needs review: Project Manager");
        summary.Should().NotContain("React ✅");
    }

    [Fact]
    public void ReconcileService_FlagsRoleOwner_AndMatchesDraftItem()
    {
        var extraction = new ExtractionResult
        {
            MeetingName = "Bridge Meeting 2",
            MeetingDate = "2026-03-05",
            Topics =
            [
                new ExtractedTopic
                {
                    Title = "Permits",
                    Type = "Recurring",
                    ActionItems =
                    [
                        new ExtractedActionItem
                        {
                            Title = "Submit city permit applications",
                            ResponsibleName = "Bob",
                            OwnerType = "person",
                            DueDate = "2026-03-10",
                            Priority = 2,
                            AbsentHint = false,
                            EvidenceQuote = "Bob will finish the city permit applications.",
                        },
                        new ExtractedActionItem
                        {
                            Title = "Send weekly status reports",
                            ResponsibleName = "Project Manager",
                            OwnerType = "role_or_unknown",
                            DueDate = "2026-03-06",
                            Priority = 3,
                            AbsentHint = false,
                            EvidenceQuote = "PM will send weekly status reports.",
                        },
                    ],
                },
            ],
        };

        var users = new List<DocketUserDto>
        {
            new() { Id = "u-bob", DisplayName = "Bob Smith", Email = "bob@example.com" },
            new() { Id = "u-pm", DisplayName = "Project Manager", Email = "pm@example.com" },
        };

        var draft = new DocketMinutesDetailDto
        {
            Id = "m-2",
            SeriesId = "s-1",
            Topics =
            [
                new DocketTopicDto
                {
                    Id = "t-1",
                    Title = "Permits",
                    Type = "Recurring",
                    ActionItems =
                    [
                        new DocketActionItemDto
                        {
                            Id = "ai-carried",
                            Title = "Submit permit applications",
                            Status = "Open",
                            ResponsibleId = "u-bob",
                            Priority = 2,
                        },
                    ],
                },
            ],
        };

        var items = ReconcileService.BuildReviewItems(extraction, users, draft);
        items.Should().HaveCount(2);

        items[0].ResponsibleId.Should().Be("u-bob");
        items[0].MatchAction.Should().Be("update_existing");
        items[0].MatchedActionItemId.Should().Be("ai-carried");

        // Role owners must never auto-resolve even if a user has that display name
        items[1].ResponsibleId.Should().BeNull();
        items[1].MatchAction.Should().Be("create_new");
    }
}
