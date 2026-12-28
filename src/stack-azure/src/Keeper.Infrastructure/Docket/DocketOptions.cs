namespace Keeper.Infrastructure.Docket;

public sealed class DocketOptions
{
    public const string SectionName = "Docket";
    public const string DefaultStubUserId = "00000000-0000-0000-0000-000000000001";

    public string BaseUrl { get; set; } = "https://localhost:57526";
    public bool SslVerify { get; set; } = true;
    public string StubUserId { get; set; } = DefaultStubUserId;
}
