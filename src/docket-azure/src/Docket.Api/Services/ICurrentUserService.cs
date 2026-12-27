using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Hosting;

namespace Docket.Api.Services;

/// <summary>
/// Abstracts the identity of the currently authenticated caller.
/// In v1: StubCurrentUserService returns a hardcoded user ID for development,
/// optionally overridden by the dev-only X-Dev-User-Id header in Development/Testing.
/// In production: replace with JwtCurrentUserService that reads from the Bearer token.
///
/// Register as a scoped service. All endpoints use this interface — never
/// read HttpContext.User directly in endpoint handlers.
/// </summary>
public interface ICurrentUserService
{
    Guid UserId { get; }
}

/// <summary>
/// Development stub. Returns a fixed user ID unless overridden via the
/// dev-only X-Dev-User-Id header in Development or Testing environments.
/// Replace this registration in Program.cs when real auth is introduced.
/// </summary>
public class StubCurrentUserService : ICurrentUserService
{
    public const string DevUserHeaderName = "X-Dev-User-Id";

    // This ID must exist in the database. The seed/migration creates this user.
    public static readonly Guid StubUserId = new("00000000-0000-0000-0000-000000000001");

    private readonly IHttpContextAccessor? _httpContextAccessor;
    private readonly IHostEnvironment? _environment;

    public StubCurrentUserService(
        IHttpContextAccessor? httpContextAccessor = null,
        IHostEnvironment? environment = null)
    {
        _httpContextAccessor = httpContextAccessor;
        _environment = environment;
    }

    public Guid UserId
    {
        get
        {
            if (_environment is not null &&
                (_environment.IsDevelopment() || _environment.IsEnvironment("Testing")))
            {
                var raw = _httpContextAccessor?.HttpContext?.Request.Headers[DevUserHeaderName].FirstOrDefault();
                if (!string.IsNullOrWhiteSpace(raw) &&
                    Guid.TryParse(raw.Trim(), out var parsed) &&
                    parsed != Guid.Empty)
                {
                    return parsed;
                }
            }

            return StubUserId;
        }
    }
}
