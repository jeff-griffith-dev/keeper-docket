using System.Text.Json.Serialization;
using Keeper.Api.Configuration;
using Keeper.Api.Endpoints;
using Keeper.Api.Teams;
using Keeper.Core.Interfaces;
using Keeper.Core.Services;
using Keeper.Infrastructure.AI;
using Keeper.Infrastructure.Docket;
using Keeper.Infrastructure.Persistence;
using Microsoft.Agents.Hosting.AspNetCore;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using Scalar.AspNetCore;

DotEnvLoader.LoadIfPresent();

var builder = WebApplication.CreateBuilder(args);

builder.Services.ConfigureHttpJsonOptions(o =>
{
    o.SerializerOptions.DefaultIgnoreCondition = JsonIgnoreCondition.Never;
    o.SerializerOptions.PropertyNameCaseInsensitive = true;
});

var dbPath = builder.Configuration["KEEPER_STAGING_DB"]
    ?? builder.Configuration["Keeper:StagingDb"]
    ?? Path.Combine(builder.Environment.ContentRootPath, "keeper-azure-staging.db");

builder.Services.AddPooledDbContextFactory<KeeperDbContext>(opt =>
    opt.UseSqlite($"Data Source={dbPath}"));

builder.Services.AddSingleton<IStagingStore, SqliteStagingStore>();

builder.Services.Configure<DocketOptions>(opt =>
{
    builder.Configuration.GetSection(DocketOptions.SectionName).Bind(opt);
    if (!string.IsNullOrWhiteSpace(builder.Configuration["DOCKET_BASE_URL"]))
    {
        opt.BaseUrl = builder.Configuration["DOCKET_BASE_URL"]!;
    }
    var sslRaw = builder.Configuration["DOCKET_SSL_VERIFY"];
    if (!string.IsNullOrWhiteSpace(sslRaw))
    {
        opt.SslVerify = !new[] { "false", "0", "no", "off" }.Contains(sslRaw.Trim().ToLowerInvariant());
    }
    if (!string.IsNullOrWhiteSpace(builder.Configuration["DOCKET_STUB_USER_ID"]))
    {
        opt.StubUserId = builder.Configuration["DOCKET_STUB_USER_ID"]!;
    }
});

builder.Services.Configure<AzureOpenAIOptions>(opt =>
{
    builder.Configuration.GetSection(AzureOpenAIOptions.SectionName).Bind(opt);
    if (!string.IsNullOrWhiteSpace(builder.Configuration["AZURE_OPENAI_ENDPOINT"]))
    {
        opt.Endpoint = builder.Configuration["AZURE_OPENAI_ENDPOINT"]!;
    }
    if (!string.IsNullOrWhiteSpace(builder.Configuration["AZURE_OPENAI_DEPLOYMENT"]))
    {
        opt.Deployment = builder.Configuration["AZURE_OPENAI_DEPLOYMENT"]!;
    }
    if (!string.IsNullOrWhiteSpace(builder.Configuration["AZURE_OPENAI_API_KEY"]))
    {
        opt.ApiKey = builder.Configuration["AZURE_OPENAI_API_KEY"]!;
    }
    if (!string.IsNullOrWhiteSpace(builder.Configuration["KEEPER_PROMPT_PATH"]))
    {
        opt.PromptPath = builder.Configuration["KEEPER_PROMPT_PATH"]!;
    }
});

builder.Services.AddHttpClient<IDocketClient, DocketClient>((sp, client) =>
{
    var opts = sp.GetRequiredService<IOptions<DocketOptions>>().Value;
    client.BaseAddress = new Uri(opts.BaseUrl.TrimEnd('/'));
    client.Timeout = TimeSpan.FromSeconds(30);
})
.ConfigurePrimaryHttpMessageHandler(sp =>
{
    var opts = sp.GetRequiredService<IOptions<DocketOptions>>().Value;
    var handler = new HttpClientHandler();
    if (!opts.SslVerify)
    {
        handler.ServerCertificateCustomValidationCallback = HttpClientHandler.DangerousAcceptAnyServerCertificateValidator;
    }
    return handler;
});

builder.Services.AddSingleton<ICommitmentExtractor, AzureAgentCommitmentExtractor>();
builder.Services.AddScoped<TranscriptStagingService>();
builder.Services.AddScoped<CommitService>();
builder.Services.AddScoped<BriefingService>();

var teamsEnabled = !string.Equals(
    builder.Configuration["KEEPER_TEAMS_ENABLED"] ?? builder.Configuration["Keeper:TeamsEnabled"],
    "false",
    StringComparison.OrdinalIgnoreCase);

var allowAnonymousTeams =
    string.Equals(builder.Configuration["AGENTSSDK_ALLOW_ANONYMOUS"], "true", StringComparison.OrdinalIgnoreCase)
    || builder.Environment.IsDevelopment()
    || builder.Environment.IsEnvironment("Testing");

if (teamsEnabled)
{
    builder.AddAgentDefaults()
        .AddAgent<KeeperTeamsAgent>()
        .AddAgentAuthorization(_ => { }, forceEnable: !allowAnonymousTeams);
}

builder.Services.AddOpenApi();

var app = builder.Build();

using (var scope = app.Services.CreateScope())
{
    var factory = scope.ServiceProvider.GetRequiredService<IDbContextFactory<KeeperDbContext>>();
    await using var db = await factory.CreateDbContextAsync();
    await db.Database.EnsureCreatedAsync();
}

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
    app.MapScalarApiReference();
}

app.MapGet("/health", () => Results.Ok(new
{
    status = "ok",
    service = "keeper-azure",
    stack = "azure",
    teamsEnabled,
    stagingDb = dbPath,
}));

app.MapProposalEndpoints();
app.MapBriefingEndpoints();

if (teamsEnabled)
{
    app.MapAgentApplicationEndpoints(requireAuth: app.IsAgentAuthorizationConfigured());
}

app.Run();

public partial class Program { }
