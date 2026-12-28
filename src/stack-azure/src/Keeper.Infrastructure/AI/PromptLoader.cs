namespace Keeper.Infrastructure.AI;

/// <summary>
/// Resolves the canonical shared prompt from src/core/prompts/extract_commitments.v1.md.
/// </summary>
public static class PromptLoader
{
    private const string RelativePromptPath = "src/core/prompts/extract_commitments.v1.md";

    public static string ResolvePromptPath(string? configuredPath = null)
    {
        if (!string.IsNullOrWhiteSpace(configuredPath))
        {
            var expanded = Path.GetFullPath(configuredPath);
            if (File.Exists(expanded))
            {
                return expanded;
            }
            throw new FileNotFoundException($"Configured Keeper prompt file not found: {expanded}");
        }

        foreach (var startDir in new[] { Directory.GetCurrentDirectory(), AppContext.BaseDirectory })
        {
            var dir = new DirectoryInfo(startDir);
            while (dir is not null)
            {
                var candidate = Path.Combine(dir.FullName, RelativePromptPath);
                if (File.Exists(candidate))
                {
                    return candidate;
                }
                dir = dir.Parent;
            }
        }

        throw new FileNotFoundException(
            $"Could not locate shared prompt '{RelativePromptPath}' walking up from working directory or app base directory.");
    }

    public static string LoadExtractionSystemPrompt(string? configuredPath = null)
        => File.ReadAllText(ResolvePromptPath(configuredPath));
}
