using System.Text.RegularExpressions;
using Keeper.Core.Services;
using Microsoft.Agents.Builder;
using Microsoft.Agents.Builder.App;
using Microsoft.Agents.Builder.State;
using Microsoft.Agents.Core.Models;

namespace Keeper.Api.Teams;

/// <summary>
/// Intake-only Microsoft Teams / Bot Framework agent (ADR-008) built on
/// the Microsoft 365 Agents SDK (Microsoft.Agents.Hosting.AspNetCore).
///
/// Stages transcripts as pending_review proposals and replies with a review link
/// to keeper-web. Never writes directly to Docket before human confirmation.
/// </summary>
public sealed partial class KeeperTeamsAgent : AgentApplication
{
    private readonly IServiceScopeFactory _scopeFactory;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly IConfiguration _configuration;
    private readonly ILogger<KeeperTeamsAgent> _logger;

    [GeneratedRegex(@"<at>.*?</at>", RegexOptions.IgnoreCase | RegexOptions.Singleline)]
    private static partial Regex TeamsMentionRegex();

    public KeeperTeamsAgent(
        AgentApplicationOptions options,
        IServiceScopeFactory scopeFactory,
        IHttpClientFactory httpClientFactory,
        IConfiguration configuration,
        ILogger<KeeperTeamsAgent> logger) : base(options)
    {
        _scopeFactory = scopeFactory;
        _httpClientFactory = httpClientFactory;
        _configuration = configuration;
        _logger = logger;

        OnActivity(ActivityTypes.Message, OnMessageActivityAsync);
        OnConversationUpdate(ConversationUpdateEvents.MembersAdded, OnMembersAddedAsync);
    }

    private string ReviewUrlFor(string proposalId)
    {
        var webBase = (_configuration["KEEPER_WEB_URL"]
            ?? _configuration["Keeper:WebUrl"]
            ?? "http://localhost:3001").TrimEnd('/');
        return $"{webBase}/app/review?id={proposalId}";
    }

    private async Task OnMembersAddedAsync(ITurnContext turnContext, ITurnState turnState, CancellationToken ct)
    {
        var recipientId = turnContext.Activity.Recipient?.Id;
        foreach (var member in turnContext.Activity.MembersAdded ?? [])
        {
            if (member.Id != recipientId)
            {
                await turnContext.SendActivityAsync(
                    MessageFactory.Text(
                        "Hi! I'm Keeper. Paste a meeting transcript or share a .txt / .md file, " +
                        "and I'll extract commitments and stage a proposal for you to review and confirm in Keeper before anything is written to Docket."),
                    ct);
            }
        }
    }

    private async Task OnMessageActivityAsync(ITurnContext turnContext, ITurnState turnState, CancellationToken ct)
    {
        var rawText = turnContext.Activity.Text ?? string.Empty;
        var cleanedText = TeamsMentionRegex().Replace(rawText, string.Empty).Trim();

        string? transcript = await TryExtractAttachmentTranscriptAsync(turnContext, ct);
        if (string.IsNullOrWhiteSpace(transcript) && cleanedText.Length > 200)
        {
            transcript = cleanedText;
        }

        if (string.IsNullOrWhiteSpace(transcript))
        {
            await turnContext.SendActivityAsync(
                MessageFactory.Text(
                    "Hi! I'm Keeper. Paste a meeting transcript (>200 characters) or share a .txt / .md file. " +
                    "I'll extract commitments and stage a proposal for you to review and confirm in Keeper before anything is written to Docket."),
                ct);
            return;
        }

        var convId = turnContext.Activity.Conversation?.Id ?? "unknown";
        var actId = turnContext.Activity.Id ?? Guid.NewGuid().ToString("N")[..8];
        var channelRef = $"{convId}:{actId}";

        try
        {
            using var scope = _scopeFactory.CreateScope();
            var stagingService = scope.ServiceProvider.GetRequiredService<TranscriptStagingService>();
            var proposal = await stagingService.StageTranscriptAsync(
                transcript: transcript,
                sourceChannel: "teams",
                channelRef: channelRef,
                ct: ct);

            var summary = ExtractionValidator.SummarizeStagedProposal(
                proposal.Extraction,
                proposal.Id,
                ReviewUrlFor(proposal.Id));

            await turnContext.SendActivityAsync(MessageFactory.Text(summary), ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Teams transcript staging failed for {ChannelRef}.", channelRef);
            await turnContext.SendActivityAsync(
                MessageFactory.Text($"Couldn't extract/stage commitments. Error: {ex.Message}"),
                ct);
        }
    }

    private async Task<string?> TryExtractAttachmentTranscriptAsync(ITurnContext turnContext, CancellationToken ct)
    {
        var attachments = turnContext.Activity.Attachments;
        if (attachments is null || attachments.Count == 0)
        {
            return null;
        }

        foreach (var att in attachments)
        {
            var ctType = (att.ContentType ?? string.Empty).ToLowerInvariant();
            var name = (att.Name ?? string.Empty).ToLowerInvariant();
            var isTextFile = ctType.StartsWith("text/plain", StringComparison.Ordinal)
                || ctType.StartsWith("text/markdown", StringComparison.Ordinal)
                || name.EndsWith(".txt", StringComparison.Ordinal)
                || name.EndsWith(".md", StringComparison.Ordinal);

            if (!isTextFile)
            {
                continue;
            }

            if (att.Content is string inlineContent && !string.IsNullOrWhiteSpace(inlineContent))
            {
                return inlineContent;
            }

            if (!string.IsNullOrWhiteSpace(att.ContentUrl) &&
                Uri.TryCreate(att.ContentUrl, UriKind.Absolute, out var uri) &&
                (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps))
            {
                var client = _httpClientFactory.CreateClient();
                return await client.GetStringAsync(uri, ct);
            }
        }

        return null;
    }
}
