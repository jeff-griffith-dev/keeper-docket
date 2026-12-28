using System.ClientModel;
using Azure.AI.OpenAI;
using Azure.Identity;
using Keeper.Core.Interfaces;
using Keeper.Core.Models;
using Keeper.Core.Services;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using Microsoft.Extensions.Options;
using OpenAI;

namespace Keeper.Infrastructure.AI;

/// <summary>
/// Commitment extractor powered by Microsoft Agent Framework (ADR-004):
/// AzureOpenAIClient / Foundry OpenAI v1 -> IChatClient -> ChatClientAgent, using the shared
/// stack-neutral prompt from src/core/prompts/extract_commitments.v1.md.
/// </summary>
public sealed class AzureAgentCommitmentExtractor : ICommitmentExtractor
{
    private readonly Func<ChatClientAgent> _agentFactory;
    private readonly Lazy<ChatClientAgent> _agent;

    public AzureAgentCommitmentExtractor(IOptions<AzureOpenAIOptions> options)
    {
        var opts = options.Value;
        _agentFactory = () => CreateAzureAgent(opts);
        _agent = new Lazy<ChatClientAgent>(_agentFactory);
    }

    /// <summary>
    /// Testable constructor allowing any IChatClient (e.g., mock or fake) to be wrapped
    /// in a real Microsoft Agent Framework ChatClientAgent.
    /// </summary>
    public AzureAgentCommitmentExtractor(IChatClient chatClient, string systemPrompt)
    {
        _agentFactory = () => BuildAgent(chatClient, systemPrompt);
        _agent = new Lazy<ChatClientAgent>(_agentFactory);
    }

    private static ChatClientAgent CreateAzureAgent(AzureOpenAIOptions opts)
    {
        if (string.IsNullOrWhiteSpace(opts.Endpoint))
        {
            throw new InvalidOperationException(
                "AzureOpenAI:Endpoint (AZURE_OPENAI_ENDPOINT) is not configured.");
        }
        if (string.IsNullOrWhiteSpace(opts.Deployment))
        {
            throw new InvalidOperationException(
                "AzureOpenAI:Deployment (AZURE_OPENAI_DEPLOYMENT) is not configured.");
        }

        var rawEndpoint = opts.Endpoint.Trim();
        var endpointUri = new Uri(rawEndpoint);
        var deployment = opts.Deployment.Trim();
        var hasApiKey = !string.IsNullOrWhiteSpace(opts.ApiKey);

        IChatClient chatClient;
        if (endpointUri.AbsolutePath.Contains("/openai/v1", StringComparison.OrdinalIgnoreCase) && hasApiKey)
        {
            // Azure AI Foundry OpenAI v1 endpoint (e.g. https://<resource>.services.ai.azure.com/openai/v1/)
            // Normalize trailing /responses or /chat/completions if pasted directly from portal.
            var v1Base = new Uri($"{endpointUri.Scheme}://{endpointUri.Authority}/openai/v1/");
            var openAiClient = new OpenAIClient(
                new ApiKeyCredential(opts.ApiKey!.Trim()),
                new OpenAIClientOptions { Endpoint = v1Base });
            chatClient = openAiClient.GetChatClient(deployment).AsIChatClient();
        }
        else
        {
            // Classic Azure OpenAI / Foundry resource root URL (strip accidental /openai/... suffix)
            var baseUri = endpointUri.AbsolutePath.StartsWith("/openai", StringComparison.OrdinalIgnoreCase)
                ? new Uri($"{endpointUri.Scheme}://{endpointUri.Authority}/")
                : endpointUri;

            AzureOpenAIClient azureClient = hasApiKey
                ? new AzureOpenAIClient(baseUri, new ApiKeyCredential(opts.ApiKey!.Trim()))
                : new AzureOpenAIClient(baseUri, new DefaultAzureCredential());

            chatClient = azureClient.GetChatClient(deployment).AsIChatClient();
        }

        var systemPrompt = PromptLoader.LoadExtractionSystemPrompt(opts.PromptPath);
        return BuildAgent(chatClient, systemPrompt);
    }

    private static ChatClientAgent BuildAgent(IChatClient chatClient, string systemPrompt)
    {
        return new ChatClientAgent(
            chatClient,
            new ChatClientAgentOptions
            {
                Name = "KeeperCommitmentExtractor",
                Description = "Extracts structured meeting commitments anchored to the meeting date (extract_commitments.v1).",
                ChatOptions = new ChatOptions
                {
                    Instructions = systemPrompt,
                    ResponseFormat = ChatResponseFormat.Json,
                    Temperature = 0f,
                },
            });
    }

    public async Task<ExtractionResult> ExtractCommitmentsAsync(
        string transcript,
        string? meetingDate = null,
        CancellationToken ct = default)
    {
        var resolvedDate = !string.IsNullOrWhiteSpace(meetingDate)
            ? meetingDate.Trim()
            : ExtractionValidator.ParseMeetingDateFromTranscript(transcript);

        var dateContext = !string.IsNullOrWhiteSpace(resolvedDate)
            ? $"meeting_date: {resolvedDate}"
            : "meeting_date: unknown (do not guess relative dates without an anchor; use null)";

        var prompt = $"{dateContext}\n\nExtract all commitments from this transcript:\n\n{transcript}";

        var response = await _agent.Value.RunAsync(prompt, cancellationToken: ct);
        var rawText = response.Text ?? string.Empty;

        try
        {
            return ExtractionValidator.ParseAndValidateJson(rawText);
        }
        catch (Exception validationEx) when (validationEx is ArgumentException or InvalidOperationException)
        {
            // Single self-correction turn: feed the schema/calendar validation error back to the agent.
            var repairPrompt =
                $"{prompt}\n\n" +
                $"Previous JSON output:\n{rawText}\n\n" +
                $"Validation error: {validationEx.Message}\n" +
                "Fix the validation error (verify calendar dates like leap years, topic types, priority 1..5, and required fields) " +
                "and return ONLY valid JSON matching the schema.";

            var retryResponse = await _agent.Value.RunAsync(repairPrompt, cancellationToken: ct);
            return ExtractionValidator.ParseAndValidateJson(retryResponse.Text ?? string.Empty);
        }
    }
}
