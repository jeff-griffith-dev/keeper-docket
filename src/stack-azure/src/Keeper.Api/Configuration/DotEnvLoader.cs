namespace Keeper.Api.Configuration;

/// <summary>
/// Minimal .env loader (does not overwrite existing process environment variables).
/// Searches current directory and parent stack-azure root for a .env file.
/// </summary>
public static class DotEnvLoader
{
    public static void LoadIfPresent()
    {
        var candidates = new[]
        {
            Path.Combine(Directory.GetCurrentDirectory(), ".env"),
            Path.GetFullPath(Path.Combine(Directory.GetCurrentDirectory(), "..", "..", ".env")),
            Path.Combine(AppContext.BaseDirectory, ".env"),
        };

        var file = candidates.FirstOrDefault(File.Exists);
        if (file is null)
        {
            return;
        }

        foreach (var rawLine in File.ReadAllLines(file))
        {
            var line = rawLine.Trim();
            if (string.IsNullOrEmpty(line) || line.StartsWith('#'))
            {
                continue;
            }

            var eq = line.IndexOf('=');
            if (eq <= 0)
            {
                continue;
            }

            var key = line[..eq].Trim();
            var value = line[(eq + 1)..].Trim();
            if (value.Length >= 2 &&
                ((value.StartsWith('"') && value.EndsWith('"')) || (value.StartsWith('\'') && value.EndsWith('\''))))
            {
                value = value[1..^1];
            }

            if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable(key)))
            {
                Environment.SetEnvironmentVariable(key, value);
            }
        }
    }
}
