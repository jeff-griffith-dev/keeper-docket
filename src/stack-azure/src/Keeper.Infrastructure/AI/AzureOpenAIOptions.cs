namespace Keeper.Infrastructure.AI;

public sealed class AzureOpenAIOptions
{
    public const string SectionName = "AzureOpenAI";

    public string Endpoint { get; set; } = string.Empty;
    public string Deployment { get; set; } = string.Empty;
    public string? ApiKey { get; set; }
    public string? PromptPath { get; set; }
}
