using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Docket.Api.Services;
using FluentAssertions;
using Xunit;

namespace Docket.Tests.Integration;

/// <summary>
/// Verifies dev-only X-Dev-User-Id acting-user identity override (INT-002 Phase 1).
/// </summary>
public class DevIdentityTests : IClassFixture<UserEndpointTestFactory>
{
    private readonly UserEndpointTestFactory _factory;

    public DevIdentityTests(UserEndpointTestFactory factory)
    {
        _factory = factory;
    }

    private static HttpRequestMessage WithDevUser(HttpMethod method, string url, string? devUserId, object? body = null)
    {
        var req = new HttpRequestMessage(method, url);
        if (devUserId is not null)
            req.Headers.Add(StubCurrentUserService.DevUserHeaderName, devUserId);
        if (body is not null)
            req.Content = JsonContent.Create(body);
        return req;
    }

    [Fact]
    public async Task DevUserHeader_AllowsActingAsRealUser_ForOpenItemsAndNoteAuthor()
    {
        var client = _factory.CreateClient();

        // 1. Create a real user (Priya)
        var email = $"priya-{Guid.NewGuid():N}@docket.local";
        var createUserRes = await client.PostAsJsonAsync("/users", new
        {
            email,
            displayName = "Priya Patel"
        });
        createUserRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var priya = await createUserRes.Content.ReadFromJsonAsync<JsonElement>();
        var priyaId = priya.GetProperty("id").GetGuid();

        // 2. As default StubUser (moderator), create a series, add Priya as Invited, create Draft Minutes + Topic + ActionItem for Priya
        var seriesRes = await client.PostAsJsonAsync("/series", new { name = "Dev Identity Weekly", project = "Bridge" });
        seriesRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var seriesId = (await seriesRes.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("id").GetGuid();

        var addPartRes = await client.PostAsJsonAsync($"/series/{seriesId}/participants", new
        {
            userId = priyaId,
            role = "Invited"
        });
        addPartRes.StatusCode.Should().Be(HttpStatusCode.Created);

        var minRes = await client.PostAsJsonAsync("/minutes", new
        {
            seriesId,
            scheduledFor = "2026-12-27"
        });
        minRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var minutesId = (await minRes.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("id").GetGuid();

        var topicRes = await client.PostAsJsonAsync($"/minutes/{minutesId}/topics", new
        {
            title = "Structural Review",
            type = "Recurring"
        });
        topicRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var topicId = (await topicRes.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("id").GetGuid();

        var itemRes = await client.PostAsJsonAsync($"/topics/{topicId}/action-items", new
        {
            title = "Deliver updated load calculations",
            responsibleId = priyaId,
            dueDate = "2026-12-30",
            priority = 2
        });
        itemRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var itemId = (await itemRes.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("id").GetGuid();

        // 3. Without X-Dev-User-Id, requesting Priya's open items is 403 (caller is StubUserId)
        var forbiddenRes = await client.GetAsync($"/users/{priyaId}/open-items");
        forbiddenRes.StatusCode.Should().Be(HttpStatusCode.Forbidden);

        // 4. With X-Dev-User-Id = Priya, GET /users/{priyaId}/open-items succeeds and returns her item
        var priyaItemsRes = await client.SendAsync(
            WithDevUser(HttpMethod.Get, $"/users/{priyaId}/open-items", priyaId.ToString()));
        priyaItemsRes.StatusCode.Should().Be(HttpStatusCode.OK);
        var priyaItems = await priyaItemsRes.Content.ReadFromJsonAsync<JsonElement>();
        priyaItems.GetArrayLength().Should().BeGreaterThanOrEqualTo(1);
        priyaItems.EnumerateArray().Should().Contain(e =>
            e.GetProperty("id").GetGuid() == itemId &&
            e.GetProperty("assignedInAbsentia").GetBoolean());

        // 5. Acting as Priya cannot view StubUser's open items (403)
        var crossForbiddenRes = await client.SendAsync(
            WithDevUser(HttpMethod.Get, $"/users/{StubCurrentUserService.StubUserId}/open-items", priyaId.ToString()));
        crossForbiddenRes.StatusCode.Should().Be(HttpStatusCode.Forbidden);

        // 6. Acting as Priya appends a note with AuthorId == priyaId
        var noteRes = await client.SendAsync(
            WithDevUser(HttpMethod.Post, $"/action-items/{itemId}/notes", priyaId.ToString(),
                new { text = "Working on load calcs now." }));
        noteRes.StatusCode.Should().Be(HttpStatusCode.Created);
        var note = await noteRes.Content.ReadFromJsonAsync<JsonElement>();
        note.GetProperty("authorId").GetGuid().Should().Be(priyaId);
        note.GetProperty("author").GetProperty("displayName").GetString().Should().Be("Priya Patel");
    }

    [Theory]
    [InlineData("not-a-guid")]
    [InlineData("00000000-0000-0000-0000-000000000000")]
    [InlineData("")]
    public async Task DevUserHeader_MalformedOrEmpty_FallsBackToStubUser(string badHeader)
    {
        var client = _factory.CreateClient();

        var res = await client.SendAsync(
            WithDevUser(HttpMethod.Get, $"/users/{StubCurrentUserService.StubUserId}/open-items", badHeader));
        res.StatusCode.Should().Be(HttpStatusCode.OK);
    }
}
